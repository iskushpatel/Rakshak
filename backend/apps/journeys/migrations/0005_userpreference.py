from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("journeys", "0004_journey_train1_scheduled_departure")]

    operations = [
        migrations.CreateModel(
            name="UserPreference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("owner_sub", models.CharField(db_index=True, max_length=128, unique=True)),
                ("default_buffer_minutes", models.PositiveSmallIntegerField(default=30)),
                ("alert_aggressiveness", models.CharField(choices=[("early", "Early alerts"), ("balanced", "Balanced"), ("critical", "Critical only")], default="balanced", max_length=16)),
                ("email_alerts_enabled", models.BooleanField(default=False)),
                ("notification_email", models.EmailField(blank=True, max_length=254)),
                ("email_subscription_arn", models.CharField(blank=True, max_length=2048)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
