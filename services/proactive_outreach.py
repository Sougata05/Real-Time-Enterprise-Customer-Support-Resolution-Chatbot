"""Proactive outreach engine detecting delayed deliveries, failed payments, and network/billing anomalies."""

from __future__ import annotations

from typing import Any

from config import SETTINGS
from db.database import SupportDatabase
from ml.language import localize


class ProactiveOutreachEngine:
    """Monitors operational signals and reaches out to customers before they complain."""

    def __init__(self, db: SupportDatabase) -> None:
        self.db = db

    def scan_and_notify(self, customer_id: str | None = None) -> list[dict[str, Any]]:
        customers = (
            [c for c in [self.db.get_customer(customer_id)] if c]
            if customer_id
            else self.db.list_customers()
        )
        created_alerts: list[dict[str, Any]] = []

        for cust in customers:
            lang = cust.get("preferred_language", "en")
            brand = SETTINGS.industries.get(cust["industry"], {}).get("brand", "Support")
            first_name = cust["name"].split()[0]

            for rec in cust.get("records", []):
                status = rec["status"]
                issue_type = None
                template_key = None
                severity = "medium"

                if status == "DELAYED_IN_TRANSIT":
                    issue_type = "delayed_delivery"
                    template_key = "proactive_delay"
                    severity = "high"
                elif status == "PAYMENT_FAILED":
                    issue_type = "failed_payment"
                    template_key = "proactive_payment"
                    severity = "high"
                elif status == "TOWER_DEGRADATION":
                    issue_type = "network_degradation"
                    template_key = "proactive_telecom"
                    severity = "medium"

                if not issue_type or not template_key:
                    continue

                outreach_msg = localize(
                    lang,
                    template_key,
                    name=first_name,
                    brand=brand,
                    record_id=rec["record_id"],
                    title=rec["title"],
                    eta=rec["eta"],
                )

                with self.db.transaction():
                    # Avoid duplicate alerts for the same customer+record+issue atomically.
                    existing = [
                        a
                        for a in self.db.list_proactive_alerts(cust["customer_id"])
                        if a["record_id"] == rec["record_id"] and a["issue_type"] == issue_type
                    ]
                    if existing:
                        continue

                    conv = self.db.create_conversation(
                        customer_id=cust["customer_id"],
                        industry=cust["industry"],
                        detected_language=lang,
                        is_proactive=True,
                    )
                    self.db.add_message(
                        conversation_id=conv["conversation_id"],
                        sender="bot",
                        text=outreach_msg,
                        language=lang,
                        intent=f"proactive_{issue_type}",
                        confidence=0.95,
                        sentiment_score=0.25,
                        anger_score=0.0,
                        tone_used="proactive_helpful",
                        metadata={"proactive_record_id": rec["record_id"]},
                    )
                    alert = self.db.create_proactive_alert(
                        customer_id=cust["customer_id"],
                        record_id=rec["record_id"],
                        issue_type=issue_type,
                        severity=severity,
                        language=lang,
                        outreach_message=outreach_msg,
                        conversation_id=conv["conversation_id"],
                        status="sent",
                    )
                    created_alerts.append(alert)

        return created_alerts
