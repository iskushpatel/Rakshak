import uuid
from django.db import models

class Journey(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        WATCHING = "watching", "Watching"
        TIGHT = "tight", "Tight connection"
        HIGH_RISK = "high_risk", "High risk"
        MISSED = "missed", "Connection missed"
        SAFE = "safe", "Safe"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    train1_number = models.CharField(max_length=12)
    train1_from = models.CharField(max_length=100)
    train1_to = models.CharField(max_length=100)
    train1_scheduled_departure = models.DateTimeField(null=True, blank=True)
    train1_scheduled_arrival = models.DateTimeField()
    train2_number = models.CharField(max_length=12)
    train2_from = models.CharField(max_length=100)
    train2_to = models.CharField(max_length=100)
    train2_scheduled_departure = models.DateTimeField()
    junction_station = models.CharField(max_length=100)
    preferred_buffer_minutes = models.PositiveSmallIntegerField(default=30)
    # Cognito subject; identifies the owning account without copying sensitive profile data.
    owner_sub = models.CharField(max_length=128, db_index=True, blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    share_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.train1_number} → {self.train2_number} ({self.status})"


class JourneyEvent(models.Model):
    journey=models.ForeignKey(Journey,related_name="events",on_delete=models.CASCADE)
    event_type=models.CharField(max_length=40)
    message=models.CharField(max_length=500)
    risk_score=models.PositiveSmallIntegerField(null=True,blank=True)
    risk_level=models.CharField(max_length=16,blank=True)
    source=models.CharField(max_length=40,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=["-created_at"]

class AccuracyRecord(models.Model):
    journey=models.OneToOneField(Journey,related_name="accuracy",on_delete=models.CASCADE)
    predicted_outcome=models.CharField(max_length=40)
    actual_outcome=models.CharField(max_length=40)
    was_correct=models.BooleanField()
    notes=models.CharField(max_length=500,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)

class UserPreference(models.Model):
    owner_sub=models.CharField(max_length=128,unique=True,db_index=True)
    default_buffer_minutes=models.PositiveSmallIntegerField(default=30)
    alert_aggressiveness=models.CharField(max_length=16,choices=[("early","Early alerts"),("balanced","Balanced"),("critical","Critical only")],default="balanced")
    email_alerts_enabled=models.BooleanField(default=False)
    notification_email=models.EmailField(blank=True)
    email_subscription_arn=models.CharField(max_length=2048,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
