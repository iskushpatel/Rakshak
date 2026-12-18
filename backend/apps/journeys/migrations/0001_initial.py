# Generated manually for the initial journey schema.
import django.db.models.deletion
import uuid
from django.db import migrations, models

class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [migrations.CreateModel(name="Journey", fields=[("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)), ("train1_number", models.CharField(max_length=12)), ("train1_from", models.CharField(max_length=100)), ("train1_to", models.CharField(max_length=100)), ("train1_scheduled_arrival", models.DateTimeField()), ("train2_number", models.CharField(max_length=12)), ("train2_from", models.CharField(max_length=100)), ("train2_to", models.CharField(max_length=100)), ("train2_scheduled_departure", models.DateTimeField()), ("junction_station", models.CharField(max_length=100)), ("preferred_buffer_minutes", models.PositiveSmallIntegerField(default=30)), ("status", models.CharField(choices=[("draft", "Draft"), ("watching", "Watching"), ("tight", "Tight connection"), ("high_risk", "High risk"), ("missed", "Connection missed"), ("safe", "Safe"), ("completed", "Completed"), ("cancelled", "Cancelled")], default="draft", max_length=16)), ("share_token", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)), ("created_at", models.DateTimeField(auto_now_add=True)), ("started_at", models.DateTimeField(blank=True, null=True)), ("completed_at", models.DateTimeField(blank=True, null=True))])]
