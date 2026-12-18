"""Scheduled EventBridge risk evaluator backed by DynamoDB and SNS."""
import json, logging, os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from datetime import datetime, timezone
import time
from zoneinfo import ZoneInfo
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key
from risk import assess_connection_risk
logger=logging.getLogger(); logger.setLevel(logging.INFO)

_secret_client = None
_cached_api_key = None
_api_key_cache_expires_at = 0.0

def _get_railcore_api_key():
    direct_key = os.environ.get("RAILCORE_API_KEY")
    if direct_key:
        return direct_key

    secret_arn = os.environ.get("RAILCORE_API_KEY_SECRET_ARN")
    if not secret_arn:
        return None

    global _secret_client, _cached_api_key, _api_key_cache_expires_at
    now = time.monotonic()
    if _cached_api_key and now < _api_key_cache_expires_at:
        return _cached_api_key

    if _secret_client is None:
        _secret_client = boto3.client(
            "secretsmanager",
            region_name=os.environ.get("AWS_REGION", "ap-south-1"),
            config=Config(
                connect_timeout=2,
                read_timeout=3,
                retries={"total_max_attempts": 2, "mode": "standard"},
            ),
        )
    try:
        response = _secret_client.get_secret_value(SecretId=secret_arn)
    except _secret_client.exceptions.ResourceNotFoundException:
        logger.error("Configured RailCore API key secret was not found")
        return None
    except ClientError as exc:
        logger.warning(
            "Could not read RailCore API key secret: %s",
            exc.response.get("Error", {}).get("Code", "ClientError"),
        )
        return None

    api_key = response.get("SecretString")
    if not api_key:
        logger.warning("Configured RailCore API key secret has no string value")
        return None
    _cached_api_key = api_key
    _api_key_cache_expires_at = now + 300
    return api_key

def _fetch_train_status(event, table):
    number=event.get("train_number"); run_date=event.get("train_journey_date")
    if not number or not run_date: return None,"train_reference_missing"
    scheduled_start=event.get("scheduled_train_departure")
    if scheduled_start:
        try:
            if datetime.fromisoformat(scheduled_start.replace("Z","+00:00")) > datetime.now(timezone.utc):
                return None,"train_not_departed"
        except (TypeError,ValueError):
            return None,"invalid_scheduled_departure"
    api_key=_get_railcore_api_key()
    if not api_key: return None,"api_key_unavailable"
    # A schedule tick and an interactive refresh can overlap. Reserve one
    # per-journey provider attempt per polling window before consuming the
    # account-wide RailCore budget. The sentinel key sorts before timestamped
    # live-state rows, so normal latest-state queries continue to work.
    now=int(time.time())
    cooldown=max(60,int(os.environ.get("RAKSHAK_POLL_MINUTES","15"))*60)
    try:
        table.update_item(
            Key={"journey_id":str(event.get("journey_id")),"updated_at":"!PROVIDER_POLL"},
            UpdateExpression="SET last_attempt_epoch=:now, expires_at=:expiry",
            ConditionExpression="attribute_not_exists(last_attempt_epoch) OR last_attempt_epoch <= :cutoff",
            ExpressionAttributeValues={":now":now,":cutoff":now-cooldown,":expiry":now+86400},
        )
    except ClientError as exc:
        if exc.response.get("Error",{}).get("Code") != "ConditionalCheckFailedException":
            raise
        logger.info("Recent live-status request already reserved",extra={"journey_id":event.get("journey_id")})
        return None,"provider_cooldown"
    # Keep all RailCore operations inside one shared app-side request budget.
    if not _reserve_provider_request(table):
        return None,"request_budget_exhausted"
    query=urlencode({"date":run_date})
    request=Request(f"https://ir.railcore.tech/v1/trains/{number}/live?{query}",headers={"X-RailCore-Key":api_key,"Accept":"application/json","User-Agent":"Rakshak/1.0"})
    try:
        with urlopen(request,timeout=8) as response: payload=json.loads(response.read())
    except HTTPError as exc:
        logger.warning("Live train provider returned HTTP %s",exc.code)
        return None,f"provider_http_{exc.code}"
    except (URLError,TimeoutError) as exc:
        logger.warning("Live train provider network request failed: %s",type(exc).__name__)
        return None,"provider_network_error"
    except (json.JSONDecodeError,UnicodeDecodeError):
        logger.warning("Live train provider returned invalid JSON")
        return None,"provider_invalid_response"
    if not payload.get("success") or not isinstance(payload.get("data"),dict):
        error=payload.get("error") or {}
        error_code=error.get("code") if isinstance(error,dict) else None
        safe_codes={"MISSING_API_KEY","INVALID_API_KEY","API_KEY_DISABLED","API_KEY_EXPIRED","SCOPE_MISSING","PLAN_ENDPOINT_DISABLED","CREDITS_EXHAUSTED","RATE_LIMITED","NOT_FOUND","UPSTREAM_UNAVAILABLE","UPSTREAM_TIMEOUT","METERING_UNAVAILABLE"}
        reason=f"provider_{error_code.lower()}" if error_code in safe_codes else "provider_no_usable_status"
        logger.warning("Live train provider returned no usable status (%s)",error_code if error_code in safe_codes else "unclassified")
        return None,reason
    data=payload["data"]
    delay=data.get("delay_minutes")
    if not isinstance(delay,int) or isinstance(delay,bool):
        logger.info("RailCore response did not include a numeric delay")
        return None,"delay_not_reported"
    freshness=data.get("freshness") or {}
    return {"current_delay_minutes":delay,"source":"railcore","confidence":data.get("confidence", "unknown"),"updated_at":freshness.get("retrieved_at") or datetime.now(timezone.utc).isoformat(),"last_reported_at":data.get("last_reported_at"),"train_status":data.get("status_text","")},"railcore"

def _reserve_provider_request(table):
    """Atomically reserve one RailCore request against the India-day and month caps."""
    local_date=datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Kolkata")).date()
    month_key=f"RAILCORE#month#{local_date:%Y-%m}"
    monthly_limit=int(os.environ.get("RAILCORE_MONTHLY_BUDGET","450"))
    daily_limit=int(os.environ.get("RAILCORE_DAILY_BUDGET","90"))
    day_counter=f"day_{local_date:%Y%m%d}"
    try:
        table.update_item(
            Key={"journey_id":month_key,"updated_at":"BUDGET"},
            UpdateExpression="SET request_count = if_not_exists(request_count, :zero) + :one, #day_counter = if_not_exists(#day_counter, :zero) + :one",
            ConditionExpression="(attribute_not_exists(request_count) OR request_count < :monthly_limit) AND (attribute_not_exists(#day_counter) OR #day_counter < :daily_limit)",
            ExpressionAttributeNames={"#day_counter":day_counter},
            ExpressionAttributeValues={":zero":0,":one":1,":monthly_limit":monthly_limit,":daily_limit":daily_limit},
        )
    except ClientError as exc:
        if exc.response.get("Error",{}).get("Code") != "ConditionalCheckFailedException":
            raise
        logger.warning("Live train provider request budget reached")
        return False
    return True

def _search_alternatives(event, table):
    """Search later same-day trains. Requires a RailCore key with journeys:read."""
    origin=event.get("from_station_code"); destination=event.get("to_station_code")
    run_date=event.get("journey_date"); earliest=event.get("earliest_departure")
    if not origin or not destination or not run_date or not earliest:
        return {"statusCode":400,"body":json.dumps({"detail":"Station codes, journey date, and earliest departure are required."})}
    api_key=_get_railcore_api_key()
    if not api_key:
        return {"statusCode":503,"body":json.dumps({"detail":"RailCore credential is not configured."})}
    try:
        if not _reserve_provider_request(table):
            return {"statusCode":429,"body":json.dumps({"detail":"Rakshak's RailCore request budget is exhausted for this quota period."})}
        query=urlencode({"from":origin,"to":destination,"date":run_date,"match":"station","trains":"reserved"})
        request=Request(f"https://ir.railcore.tech/v1/routes/trains?{query}",headers={"X-RailCore-Key":api_key,"Accept":"application/json","User-Agent":"Rakshak/1.0"})
        with urlopen(request,timeout=8) as response:
            payload=json.loads(response.read())
    except HTTPError as exc:
        code={401:"railcore_authentication",403:"railcore_scope_missing",404:"no_route_options",429:"railcore_quota_exhausted",402:"railcore_quota_exhausted"}.get(exc.code,"railcore_unavailable")
        logger.warning("RailCore route search returned HTTP %s",exc.code)
        status=403 if exc.code==403 else 429 if exc.code in (402,429) else 502 if exc.code>=500 else 400
        message={"railcore_scope_missing":"The RailCore key needs the journeys:read scope.","no_route_options":"RailCore found no trains for that route and date.","railcore_quota_exhausted":"RailCore's account quota is exhausted.","railcore_authentication":"RailCore rejected its stored credential.","railcore_unavailable":"RailCore route search is temporarily unavailable."}.get(code,"Could not search alternative trains.")
        return {"statusCode":status,"body":json.dumps({"code":code,"detail":message})}
    except (URLError,TimeoutError) as exc:
        logger.warning("RailCore route search network request failed: %s",type(exc).__name__)
        return {"statusCode":502,"body":json.dumps({"detail":"Rakshak could not reach RailCore route search."})}
    except (json.JSONDecodeError,UnicodeDecodeError):
        return {"statusCode":502,"body":json.dumps({"detail":"RailCore returned an unreadable route-search response."})}
    if not payload.get("success") or not isinstance(payload.get("data"),dict):
        error=payload.get("error") or {}
        code=error.get("code") if isinstance(error,dict) else None
        message="The RailCore key needs the journeys:read scope." if code=="SCOPE_MISSING" else "RailCore could not find matching trains for that date."
        return {"statusCode":403 if code=="SCOPE_MISSING" else 502,"body":json.dumps({"code":"railcore_scope_missing" if code=="SCOPE_MISSING" else "route_search_failed","detail":message})}
    try:
        earliest_dt=datetime.fromisoformat(earliest.replace("Z","+00:00")).astimezone(ZoneInfo("Asia/Kolkata"))
        target_date=datetime.fromisoformat(run_date).date()
    except (TypeError,ValueError):
        return {"statusCode":400,"body":json.dumps({"detail":"Invalid journey date or earliest departure."})}
    weekday=target_date.strftime("%a").upper()
    trains=payload["data"].get("trains") or []
    candidates=[]
    for train in trains:
        try:
            if str(train.get("train_number")) == str(event.get("exclude_train_number", "")):
                continue
            departure_time=datetime.strptime(train["departure_time"],"%H:%M").time()
            departure_dt=datetime.combine(target_date,departure_time,tzinfo=ZoneInfo("Asia/Kolkata"))
            running_days=train.get("running_days") or []
            if weekday not in running_days or departure_dt < earliest_dt:
                continue
            candidates.append({"train_number":str(train["train_number"]),"train_name":train.get("extended_train_name") or train.get("train_name") or "Train","from_station_name":train.get("from_station_name"),"to_station_name":train.get("to_station_name"),"departure_at":departure_dt.isoformat(),"arrival_time":train.get("arrival_time"),"duration_minutes":train.get("duration_minutes"),"classes":train.get("classes") or []})
        except (KeyError,TypeError,ValueError):
            continue
    candidates.sort(key=lambda item:item["departure_at"])
    return {"statusCode":200,"body":json.dumps({"alternatives":candidates[:8],"journey_date":run_date,"from_station_code":origin,"to_station_code":destination,"earliest_departure":earliest_dt.isoformat(),"source":"RailCore route search","caveat":"Schedules are not a ticket or seat guarantee. Confirm running status, availability, station, and ticket directly before changing plans."})}

def _fresh_provider_state(state):
    if state.get("source") != "railcore" or state.get("current_delay_minutes") is None: return False
    try:
        updated=datetime.fromisoformat(state["updated_at"].replace("Z","+00:00"))
        age=(datetime.now(timezone.utc)-updated.astimezone(timezone.utc)).total_seconds()
        return -300 <= age <= int(os.environ.get("RAKSHAK_MAX_STATUS_AGE_SECONDS","1800"))
    except (KeyError,TypeError,ValueError):
        return False

def handler(event, _context):
    event=event.get("detail",event)
    ddb=boto3.resource("dynamodb"); table=ddb.Table(os.environ["LIVE_STATE_TABLE"])
    if event.get("action")=="search_alternatives":
        return _search_alternatives(event,table)
    journey_id=event.get("journey_id")
    if not journey_id: return {"statusCode":400,"body":json.dumps({"error":"journey_id required"})}
    live,source_reason=_fetch_train_status(event,table)
    if live:
        table.put_item(Item={"journey_id":journey_id,**live})
    response=table.query(KeyConditionExpression=Key("journey_id").eq(journey_id),ScanIndexForward=False,Limit=1)
    rows=response.get("Items") or []
    state=rows[0] if rows else {}
    required=("scheduled_arrival","scheduled_departure")
    if not all(event.get(k) for k in required): logger.info("No journey schedule payload; state refresh only",extra={"journey_id":journey_id}); return {"statusCode":200,"body":json.dumps({"journey_id":journey_id,"state":state})}
    fresh=_fresh_provider_state(state)
    source="railcore" if fresh else "stale" if state.get("source")=="railcore" else "unavailable"
    assessment=assess_connection_risk(scheduled_arrival=datetime.fromisoformat(event["scheduled_arrival"]),scheduled_departure=datetime.fromisoformat(event["scheduled_departure"]),current_delay_minutes=int(state["current_delay_minutes"]) if fresh else None,preferred_buffer_minutes=int(event.get("preferred_buffer_minutes",30)),platform_change_minutes=int(event.get("platform_change_minutes",10)),status_updated_at=datetime.fromisoformat(state["updated_at"]) if fresh else None)
    result=assessment.__dict__.copy()
    if source == "railcore":
        provider_confidence=state.get("confidence",assessment.confidence)
        if provider_confidence in ("high","medium","low","unknown"): result["confidence"]=provider_confidence
        if result["risk_level"] == "safe" and result["confidence"] in ("low","unknown"):
            result.update({"risk_level":"watching","risk_score":max(30,result["risk_score"]),"recommended_action":"Live-status confidence is low; verify the train status directly with the railway."})
    elif source in ("stale","unavailable"):
        reasons={"request_budget_exhausted":"Rakshak's RailCore request allowance is exhausted for this quota period.","provider_cooldown":"A live-status check was already requested in this polling window; the latest available status is being reused.","train_not_departed":"Live train status will be checked after the first train is scheduled to depart.","api_key_unavailable":"The server could not load the RailCore credential.","provider_http_401":"RailCore rejected the credential; check key validity and signing requirements.","provider_http_403":"RailCore denied this request; check the live:read scope and plan.","provider_http_404":"RailCore has no run for this train on the requested service date.","provider_http_429":"RailCore's daily or per-minute allowance is exhausted.","delay_not_reported":"RailCore has not reported a usable delay for this train yet.","provider_no_usable_status":"RailCore did not return usable live train data.","provider_invalid_response":"RailCore returned an unreadable response.","provider_network_error":"Rakshak could not reach RailCore; retry later.","invalid_scheduled_departure":"The scheduled train departure time is invalid.","train_reference_missing":"Train number or service date is missing from the monitoring request."}
        detail=reasons.get(source_reason,"Fresh live train status is unavailable.")
        result["recommended_action"]=detail+" Verify directly with the railway. "+result["recommended_action"]
    result.update({"journey_id":journey_id,"source":source,"source_reason":source_reason,"evaluated_at":datetime.now(timezone.utc).isoformat()})
    table.update_item(Key={"journey_id":journey_id,"updated_at":state.get("updated_at",result["evaluated_at"])},UpdateExpression="SET risk_score=:s,risk_level=:l,confidence=:c,recommended_action=:a,source_reason=:r,evaluated_at=:e",ExpressionAttributeValues={":s":result["risk_score"],":l":result["risk_level"],":c":result["confidence"],":a":result["recommended_action"],":r":source_reason,":e":result["evaluated_at"]})
    previous=state.get("risk_level")
    severity={"safe":0,"watching":1,"tight":2,"high_risk":3,"missed":4}
    minimum_alert_severity={"early":2,"balanced":3,"critical":4}.get(event.get("alert_aggressiveness","balanced"),3)
    if result["risk_level"] in ("tight","high_risk","missed") and severity[result["risk_level"]] >= minimum_alert_severity and severity[result["risk_level"]] > severity.get(previous,0) and os.environ.get("ALERT_TOPIC_ARN"):
        owner_sub=event.get("owner_sub")
        if owner_sub:
            boto3.client("sns").publish(TopicArn=os.environ["ALERT_TOPIC_ARN"],Subject="Rakshak connection alert: "+result["risk_level"].replace("_"," ").title(),Message=json.dumps(result),MessageAttributes={"owner_sub":{"DataType":"String","StringValue":owner_sub}})
        else:
            logger.warning("Risk alert skipped because owner identity was not included",extra={"journey_id":journey_id})
    logger.info("Risk evaluation complete",extra={"journey_id":journey_id,"risk_level":result["risk_level"]})
    return {"statusCode":200,"body":json.dumps(result)}
