"""DynamoDB live-state access using the configured composite primary key."""
import os
from datetime import datetime,timezone
import boto3
from boto3.dynamodb.conditions import Key

def _table():
    name=os.environ.get("RAKSHAK_LIVE_TABLE")
    if not name: raise RuntimeError("RAKSHAK_LIVE_TABLE is required")
    return boto3.resource("dynamodb",region_name=os.environ.get("AWS_REGION")).Table(name)

def get_state(journey_id):
    state=get_latest_record(journey_id)
    # The risk Lambda may create an assessment-only row before live train data
    # exists. Do not expose that row as telemetry to callers that expect delay.
    return state if state and "current_delay_minutes" in state else None

def get_latest_record(journey_id):
    rows=_table().query(KeyConditionExpression=Key("journey_id").eq(str(journey_id)),ScanIndexForward=False,Limit=1).get("Items",[])
    return rows[0] if rows else None

def put_state(journey_id,delay_minutes,source="operator_simulation",confidence="medium"):
    now=datetime.now(timezone.utc).isoformat(); item={"journey_id":str(journey_id),"updated_at":now,"current_delay_minutes":int(delay_minutes),"source":source,"confidence":confidence}
    _table().put_item(Item=item); return item

def write_assessment(journey_id,state,assessment):
    if not state: return
    table=_table(); table.update_item(Key={"journey_id":str(journey_id),"updated_at":state["updated_at"]},UpdateExpression="SET risk_score=:s,risk_level=:l,confidence=:c,recommended_action=:a,evaluated_at=:e",ExpressionAttributeValues={":s":assessment["risk_score"],":l":assessment["risk_level"],":c":assessment["confidence"],":a":assessment["recommended_action"],":e":datetime.now(timezone.utc).isoformat()})

