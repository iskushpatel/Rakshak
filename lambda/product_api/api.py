"""Rakshak public HTTP API for journeys, AWS monitoring and sharing."""
import json,os,uuid,base64
from datetime import datetime,timezone
from decimal import Decimal
import boto3
from boto3.dynamodb.conditions import Key
ddb=boto3.resource("dynamodb"); table=ddb.Table(os.environ["JOURNEY_TABLE"]); live=ddb.Table(os.environ["LIVE_STATE_TABLE"]); lam=boto3.client("lambda"); sns=boto3.client("sns")
def response(code,data): return {"statusCode":code,"headers":{"Content-Type":"application/json","Access-Control-Allow-Origin":"*","Access-Control-Allow-Headers":"Content-Type,Authorization","Access-Control-Allow-Methods":"GET,POST,OPTIONS,DELETE"},"body":json.dumps(data,default=lambda x:float(x) if isinstance(x,Decimal) else x)}
def event(j,kind,msg,risk=None): table.put_item(Item={"journey_id":j["id"],"updated_at":datetime.now(timezone.utc).isoformat(),"record_type":"event","event_id":str(uuid.uuid4()),"event_type":kind,"message":msg,"risk_level":(risk or {}).get("risk_level",""),"risk_score":(risk or {}).get("risk_score",0),"source":(risk or {}).get("source","")})
def risk(j):
 rows=live.query(KeyConditionExpression=Key("journey_id").eq(j["id"]),ScanIndexForward=False,Limit=1).get("Items",[]); state=rows[0] if rows else {}
 payload={"journey_id":j["id"],"scheduled_arrival":j["train1_scheduled_arrival"],"scheduled_departure":j["train2_scheduled_departure"],"preferred_buffer_minutes":int(j.get("preferred_buffer_minutes",30)),"current_delay_minutes":int(state.get("current_delay_minutes",0)),"status_updated_at":state.get("updated_at"),"platform_change_minutes":10}
 out=lam.invoke(FunctionName=os.environ["RISK_FUNCTION_NAME"],InvocationType="RequestResponse",Payload=json.dumps(payload).encode()); result=json.loads(out["Payload"].read()); result=json.loads(result.get("body","{}")); result["live_state"]=state; return result
def clean(item): return {k:(float(v) if isinstance(v,Decimal) else v) for k,v in item.items() if k!="record_type"}
def handler(event_,_ctx):
 try:
  method=event_.get("httpMethod","GET"); path=event_.get("path","/"); body=json.loads(event_.get("body") or "{}")
  if method=="OPTIONS": return response(200,{})
  if path.endswith("/journeys/accuracy/") or path.endswith("/journeys/accuracy"):
   items=table.scan(FilterExpression="record_type = :r",ExpressionAttributeValues={":r":"journey"}).get("Items",[]); done=[x for x in items if x.get("actual_outcome")]; correct=sum(1 for x in done if x.get("was_correct")); return response(200,{"total_journeys":len(done),"correct_predictions":correct,"accuracy_percent":round(correct*100/len(done)) if done else None})
  if "/journeys/live/" in path:
   token=path.split("/journeys/live/")[1].strip("/"); items=table.scan(FilterExpression="share_token = :t",ExpressionAttributeValues={":t":token}).get("Items",[]);
   if not items:return response(404,{"detail":"Journey not found"})
   j=items[0]; r=risk(j); ev=table.query(KeyConditionExpression=Key("journey_id").eq(j["id"]),ScanIndexForward=False,Limit=10).get("Items",[]); return response(200,{"journey":clean(j),"risk":r,"events":[clean(x) for x in ev if x.get("event_type")]})
  if "/journeys" not in path:return response(200,{"status":"ok","service":"rakshak-product-api"})
  tail=path.split("/journeys",1)[1].strip("/"); parts=tail.split("/") if tail else []
  if not parts and method=="GET":
   items=table.scan(FilterExpression="record_type = :r",ExpressionAttributeValues={":r":"journey"}).get("Items",[]); return response(200,[clean(x) for x in sorted(items,key=lambda x:x.get("created_at",""),reverse=True)])
  if not parts and method=="POST":
   required=["train1_number","train1_from","train1_to","train1_scheduled_arrival","train2_number","train2_from","train2_to","train2_scheduled_departure","junction_station"]
   if any(not body.get(k) for k in required):return response(400,{"detail":"All train and transfer fields are required."})
   if datetime.fromisoformat(body["train2_scheduled_departure"].replace("Z","+00:00"))<=datetime.fromisoformat(body["train1_scheduled_arrival"].replace("Z","+00:00")):return response(400,{"detail":"Second train must depart after the first train arrives."})
   j={**body,"id":str(uuid.uuid4()),"share_token":str(uuid.uuid4()),"status":"draft","created_at":datetime.now(timezone.utc).isoformat(),"record_type":"journey"}; table.put_item(Item=j);event(j,"created","Journey planned.");return response(201,clean(j))
  if not parts:return response(404,{"detail":"Not found"})
  rows=table.query(KeyConditionExpression=Key("journey_id").eq(parts[0]),ScanIndexForward=False).get("Items",[]); matches=[x for x in rows if x.get("record_type")=="journey"]
  if not matches:return response(404,{"detail":"Journey not found"})
  j=matches[0]; action=parts[1] if len(parts)>1 else ""
  if not action and method=="GET":return response(200,clean(j))
  if action=="start" and method=="POST":
   j["status"]="watching";j["started_at"]=datetime.now(timezone.utc).isoformat();table.put_item(Item=j)
   from boto3 import client
   scheduler=client("scheduler"); scheduler.create_schedule(Name="rakshak-"+j["id"],ScheduleExpression="rate(5 minutes)",FlexibleTimeWindow={"Mode":"OFF"},State="ENABLED",Target={"Arn":os.environ["RISK_FUNCTION_ARN"],"RoleArn":os.environ["SCHEDULER_ROLE_ARN"],"Input":json.dumps({"journey_id":j["id"],"scheduled_arrival":j["train1_scheduled_arrival"],"scheduled_departure":j["train2_scheduled_departure"],"preferred_buffer_minutes":int(j.get("preferred_buffer_minutes",30)),"platform_change_minutes":10})});event(j,"monitoring_started","Five-minute AWS risk schedule created.");return response(200,clean(j))
  if action=="risk" and method=="GET":return response(200,risk(j))
  if action=="simulate_delay" and method=="POST":
   delay=int(body.get("delay_minutes",-1));
   if delay<0 or delay>1440:return response(400,{"detail":"Delay must be between 0 and 1440 minutes."})
   now=datetime.now(timezone.utc).isoformat(); live.put_item(Item={"journey_id":j["id"],"updated_at":now,"current_delay_minutes":delay,"source":"operator_simulation","confidence":"medium"}); result=risk(j); severity={"safe":0,"watching":1,"tight":2,"high_risk":3,"missed":4}; old=j.get("status","draft");j["status"]=result["risk_level"] if result["risk_level"] not in ("safe","watching") else "watching";table.put_item(Item=j);event(j,"risk_updated",result["recommended_action"],{**result,"source":"operator_simulation"});
   if severity.get(j["status"],0)>severity.get(old,0) and j["status"] in ("tight","high_risk","missed"):sns.publish(TopicArn=os.environ["ALERT_TOPIC_ARN"],Subject="Rakshak connection risk: "+j["status"],Message=json.dumps({"journey_id":j["id"],"risk":result}))
   return response(200,{**result,"live_state":{"updated_at":now,"current_delay_minutes":delay,"source":"operator_simulation"}})
  if action=="events" and method=="GET":
   ev=table.query(KeyConditionExpression=Key("journey_id").eq(j["id"]),ScanIndexForward=False).get("Items",[]);return response(200,[clean(x) for x in ev if x.get("event_type")])
  if action in ("finish","cancel") and method=="POST":
   if action=="finish":
    outcome=body.get("actual_outcome");
    if outcome not in ("connection_made","connection_missed"):return response(400,{"detail":"actual_outcome must be connection_made or connection_missed."})
    rr=risk(j);pred="connection_missed" if rr["risk_level"] in ("high_risk","missed") else "connection_made";j.update({"status":"completed","actual_outcome":outcome,"predicted_outcome":pred,"was_correct":pred==outcome,"completed_at":datetime.now(timezone.utc).isoformat()});event(j,"completed","Reported outcome: "+outcome,{**rr,"source":"recorded"})
   else:j.update({"status":"cancelled","completed_at":datetime.now(timezone.utc).isoformat()});event(j,"cancelled","Monitoring cancelled.")
   table.put_item(Item=j)
   try:boto3.client("scheduler").delete_schedule(Name="rakshak-"+j["id"])
   except Exception:pass
   return response(200,clean(j))
  if not action and method=="DELETE":j["status"]="cancelled";table.put_item(Item=j);return response(200,clean(j))
  return response(404,{"detail":"Not found"})
 except Exception as exc:
  print(json.dumps({"level":"error","message":str(exc)}));return response(500,{"detail":"Rakshak API error","message":str(exc)})
