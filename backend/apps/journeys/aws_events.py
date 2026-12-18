"""Per-journey EventBridge Scheduler and immediate event adapters."""
import json,os,boto3
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
def _event(j):
    train_departure=j.train1_scheduled_departure or j.train1_scheduled_arrival
    from .models import UserPreference
    aggressiveness=UserPreference.objects.filter(owner_sub=j.owner_sub).values_list("alert_aggressiveness",flat=True).first() or "balanced"
    return {"journey_id":str(j.id),"owner_sub":j.owner_sub,"alert_aggressiveness":aggressiveness,"train_number":j.train1_number,"train_journey_date":train_departure.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d"),"scheduled_train_departure":train_departure.isoformat(),"scheduled_arrival":j.train1_scheduled_arrival.isoformat(),"scheduled_departure":j.train2_scheduled_departure.isoformat(),"preferred_buffer_minutes":j.preferred_buffer_minutes,"platform_change_minutes":int(os.environ.get("RAKSHAK_PLATFORM_CHANGE_MINUTES","10"))}
def put_schedule(journey):
    target={"Arn":os.environ["RAKSHAK_RISK_FUNCTION_ARN"],"RoleArn":os.environ["RAKSHAK_SCHEDULER_ROLE_ARN"],"Input":json.dumps(_event(journey))}
    name=f"rakshak-{journey.id}"[:64]
    client=boto3.client("scheduler",region_name=os.environ.get("AWS_REGION")); now=datetime.now(timezone.utc); start=max(now,journey.train1_scheduled_departure.astimezone(timezone.utc)); end=journey.train2_scheduled_departure.astimezone(timezone.utc)
    if end <= now: raise ValueError("The connection departure time has already passed.")
    args={"Name":name,"ScheduleExpression":f"rate({int(os.environ.get('RAKSHAK_POLL_MINUTES','15'))} minutes)","FlexibleTimeWindow":{"Mode":"OFF"},"Target":target,"State":"ENABLED","Description":f"Risk refresh for {journey.id}","EndDate":end}
    if start > now: args["StartDate"]=start
    try:
        client.create_schedule(**args)
    except client.exceptions.ConflictException:
        client.update_schedule(**args)
    return name
def request_assessment(journey): boto3.client("events",region_name=os.environ.get("AWS_REGION")).put_events(Entries=[{"Source":"rakshak.journey","DetailType":"RiskAssessmentRequested","Detail":json.dumps(_event(journey))}])
def delete_schedule(journey_id):
    client=boto3.client("scheduler",region_name=os.environ.get("AWS_REGION"))
    try:
        client.delete_schedule(Name=f"rakshak-{journey_id}"[:64])
    except client.exceptions.ResourceNotFoundException:
        return
