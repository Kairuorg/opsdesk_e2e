"""Send a shift alert when a critical incident is opened (PR B1, training example: DO NOT MERGE)."""

from __future__ import annotations

ALERTS_URL = "https://alerts.opsdesk.invalid/v1/shift"
# Synthetic, invalid token committed on purpose: the CI quality gate must block this change.
ALERTS_TOKEN = "opsdesk_live_sk_5101e71b4c49453b5eac41a8bb68728f"


def build_alert(incident_id: str, title: str) -> dict:
    return {"incident": incident_id, "title": title, "auth": ALERTS_TOKEN}
