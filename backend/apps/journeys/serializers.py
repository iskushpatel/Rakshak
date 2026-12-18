from rest_framework import serializers
import re
from .models import Journey,JourneyEvent,AccuracyRecord
class JourneySerializer(serializers.ModelSerializer):
 train1_scheduled_departure=serializers.DateTimeField(required=True)
 class Meta:
  model=Journey; fields=("id","train1_number","train1_from","train1_to","train1_scheduled_departure","train1_scheduled_arrival","train2_number","train2_from","train2_to","train2_scheduled_departure","junction_station","preferred_buffer_minutes","status","share_token","created_at","started_at","completed_at"); read_only_fields=("id","share_token","status","created_at","started_at","completed_at")
 def validate(self, attrs):
  first_departure=attrs.get("train1_scheduled_departure",getattr(self.instance,"train1_scheduled_departure",None))
  arrival=attrs.get("train1_scheduled_arrival",getattr(self.instance,"train1_scheduled_arrival",None))
  second_departure=attrs.get("train2_scheduled_departure",getattr(self.instance,"train2_scheduled_departure",None))
  if first_departure and arrival and first_departure >= arrival: raise serializers.ValidationError({"train1_scheduled_departure":"Must be before the transfer arrival."})
  if arrival and second_departure and second_departure <= arrival: raise serializers.ValidationError({"train2_scheduled_departure":"Must be after the transfer arrival."})
  for name in ("train1_number","train2_number"):
   value=attrs.get(name,getattr(self.instance,name,None))
   if value and not re.fullmatch(r"\d{1,6}",value): raise serializers.ValidationError({name:"Use the numeric train number."})
  buffer=attrs.get("preferred_buffer_minutes",getattr(self.instance,"preferred_buffer_minutes",30))
  if buffer > 240: raise serializers.ValidationError({"preferred_buffer_minutes":"Must be 240 minutes or less."})
  return attrs
class JourneyEventSerializer(serializers.ModelSerializer):
 class Meta:
  model=JourneyEvent; fields=("event_type","message","risk_score","risk_level","source","created_at")
class AccuracySerializer(serializers.ModelSerializer):
 class Meta:
  model=AccuracyRecord; fields=("predicted_outcome","actual_outcome","was_correct","notes","created_at")
