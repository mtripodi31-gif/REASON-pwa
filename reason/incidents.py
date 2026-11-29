"""Pure operational-health incident derivation for API, UI and future dispatchers."""
from __future__ import annotations

from datetime import datetime, timezone


def _age(value, now):
    if not value:
        return None
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if at.tzinfo is None:
            return None
        return max(0.0, (now - at.astimezone(timezone.utc)).total_seconds())
    except (TypeError, ValueError):
        return None


def evaluate_health(*, worker=None, snapshot=None, control=None, errors=None, credentials_configured=False, market_open=False, expected_protocol=None, now=None):
    now = now or datetime.now(timezone.utc)
    worker, control, errors = worker or {}, control or {}, errors or []
    worker_age, snapshot_age = _age(worker.get("at"), now), _age((snapshot or {}).get("at"), now)
    incidents = []
    def add(key, severity, message):
        incidents.append({"dedupe_key": key, "severity": severity, "state": "active", "message": message})
    if not credentials_configured:
        add("credentials-missing", "critical", "Paper broker credentials are not configured")
    if worker_age is None or worker_age >= 45 or worker.get("status") != "running":
        severity = "critical" if market_open or control.get("close_all") else "warning"
        add("worker-stale", severity, "Paper worker heartbeat is stale or stopped")
    if expected_protocol and worker and worker.get("protocol_version")!=expected_protocol:
        add("protocol-mismatch","critical","API and paper worker protocol versions do not match")
    if snapshot_age is None or snapshot_age >= (120 if market_open else 3600):
        add("snapshot-stale", "critical" if market_open else "info", "Broker snapshot is stale")
    if control.get("close_all"):
        add("close-all-pending", "critical", "Emergency close-all is pending")
    if control.get("entries_paused"):
        add("entries-paused", "warning", "New entries are paused")
    if any(error.get("order_uncertain") for error in errors):
        add("order-uncertain", "critical", "A broker order result is uncertain; entries must remain paused")
    return {"server_time": now.isoformat(), "worker_age_seconds": worker_age, "snapshot_age_seconds": snapshot_age,
            "market_open": bool(market_open), "incidents": incidents}
