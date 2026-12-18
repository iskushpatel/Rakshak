"""Risk fallback for local development when deployed Lambda is not configured."""
from datetime import datetime, timezone
from pathlib import Path
import importlib.util

_path = Path(__file__).resolve().parents[3] / "lambda" / "risk_engine" / "risk.py"
_spec = importlib.util.spec_from_file_location("rakshak_risk", _path)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

def assess_event(payload):
    assessment = _module.assess_connection_risk(scheduled_arrival=datetime.fromisoformat(payload["scheduled_arrival"]), scheduled_departure=datetime.fromisoformat(payload["scheduled_departure"]), current_delay_minutes=payload.get("current_delay_minutes"), preferred_buffer_minutes=int(payload.get("preferred_buffer_minutes",30)), platform_change_minutes=int(payload.get("platform_change_minutes",10)), status_updated_at=datetime.fromisoformat(payload["status_updated_at"]) if payload.get("status_updated_at") else None, now=datetime.now(timezone.utc))
    return assessment.__dict__
