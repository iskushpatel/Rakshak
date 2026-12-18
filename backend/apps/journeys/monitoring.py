"""Coordinate durable journey metadata with AWS live state and risk engine."""
import json
import os
from datetime import datetime, timezone as datetime_timezone
from zoneinfo import ZoneInfo
import boto3
from django.utils import timezone
from django.conf import settings
from .aws_state import get_state, put_state


def assess(journey, refresh_live=True):
    state = get_state(journey.id)
    if not refresh_live:
        from .local_risk import assess_event
        fresh=False
        if state and state.get("source")=="railcore" and state.get("updated_at"):
            try:
                updated=datetime.fromisoformat(state["updated_at"].replace("Z","+00:00"))
                age=(datetime.now(datetime_timezone.utc)-updated.astimezone(datetime_timezone.utc)).total_seconds()
                fresh=-300 <= age <= int(os.environ.get("RAKSHAK_MAX_STATUS_AGE_SECONDS","1800"))
            except (TypeError,ValueError):
                pass
        event={"scheduled_arrival":journey.train1_scheduled_arrival.isoformat(),"scheduled_departure":journey.train2_scheduled_departure.isoformat(),"preferred_buffer_minutes":journey.preferred_buffer_minutes,"platform_change_minutes":int(os.environ.get("RAKSHAK_PLATFORM_CHANGE_MINUTES","10")),"current_delay_minutes":state.get("current_delay_minutes") if fresh and state else None,"status_updated_at":state.get("updated_at") if fresh and state else None}
        result=assess_event(event)
        result["source"]="railcore" if fresh else "stale" if state and state.get("source")=="railcore" else "unavailable"
        if fresh and state.get("confidence") in ("high","medium","low","unknown"):
            result["confidence"]=state["confidence"]
            if result["risk_level"]=="safe" and result["confidence"] in ("low","unknown"):
                result.update({"risk_level":"watching","risk_score":max(30,result["risk_score"]),"recommended_action":"Live-status confidence is low; verify the train status directly with the railway."})
        if result["source"] in ("stale","unavailable"):
            reason="The latest live train status is stale." if result["source"]=="stale" else "No live train status has been recorded yet."
            result["recommended_action"]=reason+" This shared page shows a cached snapshot only. Verify directly with the railway. "+result["recommended_action"]
        result["source_reason"]="cached_snapshot_only"
        result["evaluated_at"]=state.get("evaluated_at") if state else None
        result["live_state"]=state
        return result
    from .models import UserPreference
    aggressiveness=UserPreference.objects.filter(owner_sub=journey.owner_sub).values_list("alert_aggressiveness",flat=True).first() or "balanced"
    train_departure = journey.train1_scheduled_departure or journey.train1_scheduled_arrival
    event = {"journey_id": str(journey.id), "owner_sub": journey.owner_sub, "alert_aggressiveness": aggressiveness, "train_number": journey.train1_number, "train_journey_date": train_departure.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d"), "scheduled_train_departure": train_departure.isoformat(), "scheduled_arrival": journey.train1_scheduled_arrival.isoformat(), "scheduled_departure": journey.train2_scheduled_departure.isoformat(), "preferred_buffer_minutes": journey.preferred_buffer_minutes, "platform_change_minutes": int(os.environ.get("RAKSHAK_PLATFORM_CHANGE_MINUTES", "10")), "current_delay_minutes": int(state.get("current_delay_minutes", 0)) if state else 0, "status_updated_at": state.get("updated_at") if state else None, "source": state.get("source", "unavailable") if state else "unavailable"}
    function_name = os.environ.get("RAKSHAK_RISK_FUNCTION_NAME")
    if function_name:
        response = boto3.client("lambda", region_name=os.environ.get("AWS_REGION")).invoke(FunctionName=function_name, InvocationType="RequestResponse", Payload=json.dumps(event).encode())
        payload = response["Payload"].read()
        if response.get("FunctionError"):
            raise RuntimeError("Risk Lambda invocation failed: " + payload.decode("utf-8", errors="replace")[:500])
        result = json.loads(payload)
        if "body" in result: result = json.loads(result["body"])
        if not isinstance(result, dict) or not {"risk_level", "risk_score", "recommended_action", "confidence"}.issubset(result):
            raise RuntimeError("Risk Lambda returned an incomplete assessment.")
    else:
        from .local_risk import assess_event
        result = assess_event(event)
    result["live_state"] = state
    return result


def simulate_delay(journey, delay_minutes):
    state = put_state(journey.id, delay_minutes, source="operator_simulation", confidence="medium")
    assessment = assess(journey)
    state = get_state(journey.id)
    new_status = assessment["risk_level"]
    if new_status in ("watching", "safe"): new_status = "watching"
    from .aws_state import write_assessment
    write_assessment(journey.id, state, assessment)
    journey.status = new_status
    journey.save(update_fields=["status"])
    return state, assessment
