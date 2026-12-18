import logging
import os
import json
import re
from datetime import datetime, timedelta
import boto3
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from django.utils import timezone
from django.conf import settings
from django.core.validators import validate_email
from django.core.exceptions import ValidationError as DjangoValidationError
from .models import Journey, JourneyEvent, AccuracyRecord, UserPreference
from .serializers import JourneySerializer, JourneyEventSerializer, AccuracySerializer
from .monitoring import assess, simulate_delay

logger = logging.getLogger(__name__)

class JourneyViewSet(viewsets.ModelViewSet):
    serializer_class = JourneySerializer

    def get_queryset(self):
        if settings.DEBUG:
            return Journey.objects.order_by("-created_at")
        return Journey.objects.filter(owner_sub=self.request.user.pk).order_by("-created_at")

    def perform_create(self, serializer):
        journey = serializer.save(owner_sub=str(self.request.user.pk or "local-development"))
        logger.info("Journey created", extra={"journey_id": str(journey.id)})
        JourneyEvent.objects.create(journey=journey,event_type="created",message="Journey planned.")

    def perform_update(self, serializer):
        if serializer.instance.status != Journey.Status.DRAFT:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"detail":"Only draft journeys can be edited. Cancel and create a new journey to change an active plan."})
        serializer.save()

    def destroy(self, request, *args, **kwargs):
        journey = self.get_object()
        if not settings.DEBUG:
            try:
                from .aws_events import delete_schedule
                delete_schedule(journey.id)
            except Exception:
                logger.exception("Could not delete monitoring schedule for journey deletion")
                return Response({"detail":"Could not stop AWS monitoring; journey was not deleted."},status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return super().destroy(request,*args,**kwargs)

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        journey = self.get_object()
        if journey.status == Journey.Status.COMPLETED:
            return Response({"detail": "Completed journeys cannot be restarted. Create a new journey instead."}, status=status.HTTP_409_CONFLICT)
        if journey.train2_scheduled_departure <= timezone.now():
            return Response({"detail": "The scheduled connection departure has passed. Create a new journey with future times."}, status=status.HTTP_400_BAD_REQUEST)
        restarting = journey.status == Journey.Status.CANCELLED
        try:
            from .aws_events import put_schedule
            schedule_name = put_schedule(journey)
            from .aws_events import request_assessment
            request_assessment(journey)
        except Exception:
            logger.exception("Could not create EventBridge schedule")
            try:
                from .aws_events import delete_schedule
                delete_schedule(journey.id)
            except Exception:
                logger.exception("Could not clean up a failed start schedule")
            return Response({"detail": "AWS monitoring could not start. No local-only monitoring was started; check AWS configuration and retry."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        journey.status = Journey.Status.WATCHING
        journey.started_at = timezone.now() if restarting else journey.started_at or timezone.now()
        update_fields = ["status", "started_at"]
        if restarting:
            journey.completed_at = None
            update_fields.append("completed_at")
        journey.save(update_fields=update_fields)
        logger.info("Journey monitoring %s", "restarted" if restarting else "started", extra={"journey_id": str(journey.id)})
        JourneyEvent.objects.create(journey=journey,event_type="monitoring_restarted" if restarting else "monitoring_started",message="Journey monitoring schedule restarted." if restarting else "Journey monitoring schedule started.",source="aws")
        result = self.get_serializer(journey).data
        result["schedule_name"] = schedule_name
        return Response(result)

    @action(detail=True, methods=["get"])
    def risk(self, request, pk=None):
        journey = self.get_object()
        try:
            result = assess(journey)
            if journey.status not in (Journey.Status.DRAFT,Journey.Status.COMPLETED,Journey.Status.CANCELLED):
                next_status = result.get("risk_level",Journey.Status.WATCHING)
                if next_status in (Journey.Status.WATCHING,Journey.Status.TIGHT,Journey.Status.HIGH_RISK,Journey.Status.MISSED,Journey.Status.SAFE) and journey.status != next_status:
                    journey.status = next_status
                    journey.save(update_fields=["status"])
                    JourneyEvent.objects.create(journey=journey,event_type="risk_updated",message=result.get("recommended_action","Risk refreshed."),risk_score=result.get("risk_score"),risk_level=next_status,source=result.get("source","unavailable"))
            result["journey_status"] = journey.status
            return Response(result)
        except Exception:
            logger.exception("Risk assessment failed", extra={"journey_id": str(journey.id)})
            return Response({"detail": "Risk assessment unavailable. Check AWS live-state and Lambda configuration."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @action(detail=True, methods=["get"])
    def alternatives(self, request, pk=None):
        """Search same-day later services using RailCore; this consumes one provider request."""
        journey = self.get_object()
        if journey.status in (Journey.Status.COMPLETED, Journey.Status.CANCELLED):
            return Response({"detail": "Alternative trains are only available for an active journey."}, status=status.HTTP_409_CONFLICT)
        station_code = re.compile(r"\(([A-Z0-9]{2,5})\)\s*$")
        origin_match = station_code.search(journey.junction_station or "")
        destination_match = station_code.search(journey.train2_to or "")
        if not origin_match or not destination_match:
            return Response({"detail": "Add station codes in parentheses to the transfer and destination station names, for example Bhopal Junction (BPL)."}, status=status.HTTP_400_BAD_REQUEST)
        from zoneinfo import ZoneInfo
        from .aws_state import get_state
        arrival = journey.train1_scheduled_arrival.astimezone(ZoneInfo("Asia/Kolkata"))
        state = get_state(journey.id) or {}
        delay = 0
        if state.get("source") == "railcore" and state.get("updated_at"):
            try:
                updated = datetime.fromisoformat(state["updated_at"].replace("Z", "+00:00"))
                age = (timezone.now() - updated).total_seconds()
                if -300 <= age <= 1800:
                    delay = max(0, int(state.get("current_delay_minutes", 0)))
            except (TypeError, ValueError):
                pass
        required_buffer = journey.preferred_buffer_minutes + int(os.environ.get("RAKSHAK_PLATFORM_CHANGE_MINUTES", "10"))
        earliest = arrival + timedelta(minutes=delay + required_buffer)
        function_name = os.environ.get("RAKSHAK_RISK_FUNCTION_NAME")
        if not function_name:
            return Response({"detail": "Alternative search is not connected to the risk Lambda."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        event = {"action": "search_alternatives", "from_station_code": origin_match.group(1), "to_station_code": destination_match.group(1), "journey_date": earliest.date().isoformat(), "earliest_departure": earliest.isoformat(), "exclude_train_number": journey.train2_number}
        try:
            invocation = boto3.client("lambda", region_name=os.environ.get("AWS_REGION", "ap-south-1")).invoke(FunctionName=function_name, InvocationType="RequestResponse", Payload=json.dumps(event).encode())
            raw = invocation["Payload"].read()
            if invocation.get("FunctionError"):
                logger.error("RailCore alternative search Lambda failed", extra={"journey_id": str(journey.id)})
                return Response({"detail": "Alternative train search is temporarily unavailable."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            result = json.loads(raw)
            body = json.loads(result.get("body", "{}"))
            return Response(body, status=int(result.get("statusCode", 502)))
        except Exception:
            logger.exception("Alternative train search failed", extra={"journey_id": str(journey.id)})
            return Response({"detail": "Could not search alternative trains. Check AWS and RailCore configuration."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @action(detail=True, methods=["post"])
    def simulate_delay(self, request, pk=None):
        if not settings.DEBUG and __import__("os").environ.get("RAKSHAK_ENABLE_SIMULATION", "false").lower() != "true":
            return Response({"detail": "Operator simulation is disabled."}, status=status.HTTP_404_NOT_FOUND)
        journey = self.get_object()
        try:
            delay = int(request.data["delay_minutes"])
            if delay < 0 or delay > 1440: raise ValueError
        except (KeyError, TypeError, ValueError):
            return Response({"delay_minutes": "Provide an integer from 0 to 1440."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            state, result = simulate_delay(journey, delay)
            JourneyEvent.objects.create(journey=journey,event_type="risk_updated",message=result["recommended_action"],risk_score=result["risk_score"],risk_level=result["risk_level"],source="operator_simulation")
            return Response({"live_state": state, **result})
        except Exception:
            logger.exception("Could not update live risk", extra={"journey_id": str(journey.id)})
            return Response({"detail": "Risk update failed. Check AWS configuration."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


    @action(detail=True,methods=["get"])
    def events(self,request,pk=None): return Response(JourneyEventSerializer(self.get_object().events.all(),many=True).data)

    @action(detail=True,methods=["post"])
    def finish(self,request,pk=None):
        journey=self.get_object(); outcome=request.data.get("actual_outcome")
        if journey.status in (Journey.Status.COMPLETED,Journey.Status.CANCELLED): return Response({"detail":"This journey has already ended."},status=status.HTTP_409_CONFLICT)
        if journey.status == Journey.Status.DRAFT: return Response({"detail":"Start monitoring before recording the result."},status=status.HTTP_409_CONFLICT)
        if outcome not in ("connection_made","connection_missed"): return Response({"actual_outcome":"Use connection_made or connection_missed."},status=status.HTTP_400_BAD_REQUEST)
        risk = None
        try:
            # Recording an outcome must use the latest cached assessment, not
            # make a new live-provider request after the connection has passed.
            risk = assess(journey,refresh_live=False)
        except Exception:
            logger.exception("Final risk assessment unavailable; recording actual journey outcome",extra={"journey_id":str(journey.id)})
        predicted = "prediction_unavailable"
        if risk:
            predicted = "connection_missed" if risk["risk_level"] in ("high_risk","missed") else "connection_made"
        journey.status=Journey.Status.COMPLETED; journey.completed_at=timezone.now(); journey.save(update_fields=["status","completed_at"])
        record,_=AccuracyRecord.objects.update_or_create(journey=journey,defaults={"predicted_outcome":predicted,"actual_outcome":outcome,"was_correct":predicted == outcome if risk else False,"notes":request.data.get("notes","")})
        try:
            from .aws_events import delete_schedule
            delete_schedule(journey.id)
        except Exception: logger.exception("Schedule cleanup failed")
        JourneyEvent.objects.create(journey=journey,event_type="completed",message=f"Journey completed; actual outcome: {outcome.replace('_',' ')}.",risk_level=risk["risk_level"] if risk else "",risk_score=risk["risk_score"] if risk else None)
        response = AccuracySerializer(record).data
        response["prediction_available"] = risk is not None
        return Response(response)

    @action(detail=True,methods=["post"])
    def cancel(self,request,pk=None):
        journey=self.get_object()
        if journey.status in (Journey.Status.COMPLETED,Journey.Status.CANCELLED): return Response({"detail":"This journey has already ended."},status=status.HTTP_409_CONFLICT)
        journey.status=Journey.Status.CANCELLED; journey.completed_at=timezone.now(); journey.save(update_fields=["status","completed_at"])
        try:
            from .aws_events import delete_schedule
            delete_schedule(journey.id)
        except Exception: logger.exception("Schedule cleanup failed")
        JourneyEvent.objects.create(journey=journey,event_type="cancelled",message="Journey monitoring cancelled.")
        return Response(self.get_serializer(journey).data)

@api_view(["GET"])
@permission_classes([AllowAny])
def public_live(request,token):
    journey=Journey.objects.filter(share_token=token).first()
    if not journey: return Response({"detail":"Journey not found."},status=404)
    try: risk=assess(journey,refresh_live=False)
    except Exception: risk={"risk_level":journey.status,"risk_score":None,"confidence":"unknown","recommended_action":"Current risk unavailable."}
    data=JourneySerializer(journey).data
    return Response({"journey":data,"risk":risk,"events":JourneyEventSerializer(journey.events.all()[:10],many=True).data})

@api_view(["GET"])
def accuracy_summary(request):
    records=AccuracyRecord.objects.all() if settings.DEBUG else AccuracyRecord.objects.filter(journey__owner_sub=request.user.pk)
    report_rows=list(records.select_related("journey").order_by("-created_at"))
    completed_journeys=records.count()
    predictions=records.exclude(predicted_outcome="prediction_unavailable")
    total=predictions.count(); correct=predictions.filter(was_correct=True).count()
    reports=[{"journey_id":str(record.journey_id),"actual_outcome":record.actual_outcome,"predicted_outcome":record.predicted_outcome,"was_correct":record.was_correct,"created_at":record.created_at.isoformat()} for record in report_rows]
    return Response({"completed_journeys":completed_journeys,"total_journeys":total,"correct_predictions":correct,"accuracy_percent":round(correct*100/total) if total else None,"reports":reports})

@api_view(["GET", "PATCH"])
def user_preferences(request):
    owner_sub=str(request.user.pk)
    preference,_=UserPreference.objects.get_or_create(owner_sub=owner_sub)
    topic_arn=os.environ.get("RAKSHAK_ALERT_TOPIC_ARN","")
    if request.method == "PATCH":
        if "default_buffer_minutes" in request.data:
            try: buffer=int(request.data["default_buffer_minutes"])
            except (TypeError,ValueError): return Response({"detail":"Default buffer must be a whole number."},status=400)
            if buffer < 0 or buffer > 240: return Response({"detail":"Default buffer must be between 0 and 240 minutes."},status=400)
            preference.default_buffer_minutes=buffer
        if "alert_aggressiveness" in request.data:
            aggressiveness=request.data["alert_aggressiveness"]
            if aggressiveness not in ("early","balanced","critical"): return Response({"detail":"Choose early, balanced, or critical alerting."},status=400)
            preference.alert_aggressiveness=aggressiveness
        if "notification_email" in request.data:
            email=str(request.data["notification_email"]).strip()
            if email:
                try: validate_email(email)
                except DjangoValidationError: return Response({"detail":"Enter a valid email address."},status=400)
            if email != preference.notification_email and preference.email_alerts_enabled and topic_arn and preference.email_subscription_arn and preference.email_subscription_arn != "PendingConfirmation":
                try: boto3.client("sns",region_name=os.environ.get("AWS_REGION","ap-south-1")).unsubscribe(SubscriptionArn=preference.email_subscription_arn)
                except Exception:
                    logger.exception("Could not remove previous email alert subscription",extra={"owner_sub":owner_sub})
                    return Response({"detail":"Could not safely change the alert email. Try again or turn email alerts off first."},status=503)
                preference.email_subscription_arn=""
            preference.notification_email=email
        if "email_alerts_enabled" in request.data:
            enabled=request.data["email_alerts_enabled"]
            if not isinstance(enabled,bool): return Response({"detail":"Email alert setting must be true or false."},status=400)
            if enabled and not preference.notification_email:
                return Response({"detail":"Enter an email address before enabling email alerts."},status=400)
            if enabled and not topic_arn:
                return Response({"detail":"Email alert delivery is not configured yet."},status=503)
            client=boto3.client("sns",region_name=os.environ.get("AWS_REGION","ap-south-1")) if topic_arn else None
            if enabled:
                policy=json.dumps({"owner_sub":[owner_sub]})
                subscriptions=client.list_subscriptions_by_topic(TopicArn=topic_arn).get("Subscriptions",[])
                existing=next((sub for sub in subscriptions if sub.get("Endpoint")==preference.notification_email),None)
                if existing:
                    subscription_arn=existing.get("SubscriptionArn","")
                    if subscription_arn and subscription_arn != "PendingConfirmation":
                        client.set_subscription_attributes(SubscriptionArn=subscription_arn,AttributeName="FilterPolicy",AttributeValue=policy)
                        client.set_subscription_attributes(SubscriptionArn=subscription_arn,AttributeName="FilterPolicyScope",AttributeValue="MessageAttributes")
                    preference.email_subscription_arn=subscription_arn
                else:
                    result=client.subscribe(TopicArn=topic_arn,Protocol="email",Endpoint=preference.notification_email,ReturnSubscriptionArn=True,Attributes={"FilterPolicy":policy,"FilterPolicyScope":"MessageAttributes"})
                    preference.email_subscription_arn=result.get("SubscriptionArn","")
                preference.email_alerts_enabled=True
            else:
                if preference.email_subscription_arn and preference.email_subscription_arn != "PendingConfirmation" and topic_arn:
                    try: client.unsubscribe(SubscriptionArn=preference.email_subscription_arn)
                    except Exception: logger.exception("Could not unsubscribe email alerts",extra={"owner_sub":owner_sub})
                preference.email_alerts_enabled=False
        preference.save()
    email_status="off"
    if preference.email_alerts_enabled:
        email_status="pending_confirmation" if not preference.email_subscription_arn or preference.email_subscription_arn=="PendingConfirmation" else "requested"
        if topic_arn and preference.notification_email:
            try:
                subs=boto3.client("sns",region_name=os.environ.get("AWS_REGION","ap-south-1")).list_subscriptions_by_topic(TopicArn=topic_arn).get("Subscriptions",[])
                match=next((sub for sub in subs if sub.get("Endpoint")==preference.notification_email),None)
                if match:
                    preference.email_subscription_arn=match.get("SubscriptionArn","")
                    if preference.email_subscription_arn and preference.email_subscription_arn!="PendingConfirmation":
                        policy=json.dumps({"owner_sub":[owner_sub]})
                        client=boto3.client("sns",region_name=os.environ.get("AWS_REGION","ap-south-1"))
                        client.set_subscription_attributes(SubscriptionArn=preference.email_subscription_arn,AttributeName="FilterPolicy",AttributeValue=policy)
                        client.set_subscription_attributes(SubscriptionArn=preference.email_subscription_arn,AttributeName="FilterPolicyScope",AttributeValue="MessageAttributes")
                    preference.save(update_fields=["email_subscription_arn","updated_at"])
                    email_status="pending_confirmation" if preference.email_subscription_arn=="PendingConfirmation" else "confirmed"
            except Exception:
                logger.exception("Could not read SNS subscription state",extra={"owner_sub":owner_sub})
    return Response({"default_buffer_minutes":preference.default_buffer_minutes,"alert_aggressiveness":preference.alert_aggressiveness,"email_alerts_enabled":preference.email_alerts_enabled,"notification_email":preference.notification_email,"email_status":email_status})
