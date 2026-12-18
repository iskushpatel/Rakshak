# Risk engine

The deployed Python risk engine is implemented in `lambda/risk_engine/risk.py` and invoked by the risk Lambda. It computes usable connection time as:

```text
scheduled connection minutes - fresh first-train delay - platform-change allowance
```

It compares that value with the passenger's preferred transfer buffer. A non-positive connection is scored 95 and marked `missed`. Otherwise the score starts at 20 and adds two points per minute of buffer shortfall, capped at 100. No shortfall is `safe`; a shortfall of up to 15 minutes is `tight`; larger shortfalls are `high_risk`.

RailCore status is accepted only when its source is `railcore` and its retrieval time is within the configured 30-minute freshness window. Status age sets confidence to high (up to 10 minutes), medium (up to 30 minutes), or low; unknown/stale data prevents a safe estimate from being presented as confirmed. Missing, stale, unavailable, or quota-limited status is disclosed in the recommended action. The score remains advisory and is not calibrated against a verified railway-outcome dataset. Platform-change time is an approximation.

RailCore live-status attempts share a DynamoDB atomic account budget of 450/month and 90/day (India time) and a per-journey cooldown matching the configured polling interval. Scheduled monitoring runs every 15 minutes by default, from the first train's scheduled origin departure until the connection train's departure.
