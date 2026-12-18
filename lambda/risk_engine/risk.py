"""Pure baseline connection-risk calculation; no AWS dependencies."""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

RiskLevel = Literal["safe", "watching", "tight", "high_risk", "missed"]

@dataclass(frozen=True)
class RiskAssessment:
    risk_score: int
    risk_level: RiskLevel
    recommended_action: str
    confidence: str
    usable_connection_minutes: int


def assess_connection_risk(*, scheduled_arrival: datetime, scheduled_departure: datetime,
                           current_delay_minutes: int | None, preferred_buffer_minutes: int,
                           platform_change_minutes: int = 10, status_updated_at: datetime | None = None,
                           now: datetime | None = None) -> RiskAssessment:
    """Estimate risk from remaining connection time and data freshness.

    This is an explainable timetable-based estimate, not a calibrated railway prediction.
    Naive datetimes are interpreted as local/consistent values; callers should
    pass timezone-aware timestamps in production.
    """
    current = now or datetime.now(timezone.utc)
    delay = max(0, current_delay_minutes or 0)
    connection = int((scheduled_departure - scheduled_arrival).total_seconds() // 60)
    usable = connection - delay - max(0, platform_change_minutes)
    required = max(0, preferred_buffer_minutes)

    age_minutes = None
    if status_updated_at:
        age_minutes = max(0, int((current - status_updated_at).total_seconds() // 60))
    confidence = "unknown" if age_minutes is None else ("high" if age_minutes <= 10 else "medium" if age_minutes <= 30 else "low")

    if usable <= 0:
        score, level, action = 95, "missed", "Check with railway staff for rebooking options."
    else:
        shortfall = required - usable
        score = max(0, min(100, 20 + max(0, shortfall) * 2))
        if shortfall <= 0:
            level, action = "safe", "Your planned buffer is currently intact."
        elif shortfall <= 15:
            level, action = "tight", "Prepare to change platforms promptly and watch for updates."
        else:
            level, action = "high_risk", "Contact railway staff now to discuss your connection."
        if confidence in ("low", "unknown") and level == "safe":
            level, score = "watching", max(score, 30)
            action = "Live data is stale or unavailable; verify the train status."
    return RiskAssessment(score, level, action, confidence, usable)
