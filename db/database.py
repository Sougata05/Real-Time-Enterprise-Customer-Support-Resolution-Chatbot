"""SQLite database layer for customers, conversations, handoffs, proactive outreach, surveys, and feedback."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from config import DB_PATH
from data.seed_data import SEED_CUSTOMERS, export_training_artifacts


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hash_api_key(raw_key: str, pepper: str = "") -> str:
    """Hash a raw API key using HMAC-SHA256 when peppered, otherwise SHA-256."""
    encoded_key = raw_key.encode("utf-8")
    if pepper:
        return hmac.new(pepper.encode("utf-8"), encoded_key, hashlib.sha256).hexdigest()
    return hashlib.sha256(encoded_key).hexdigest()


class SupportDatabase:
    """Thread-safe SQLite repository for the enterprise support platform."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self.seed_if_empty()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS customers (
                    customer_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    industry TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    preferred_language TEXT NOT NULL DEFAULT 'en',
                    lifetime_value REAL NOT NULL DEFAULT 0,
                    previous_interactions_json TEXT NOT NULL DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS customer_records (
                    record_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    record_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    amount REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    eta TEXT NOT NULL DEFAULT '',
                    payment_status TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    FOREIGN KEY (customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    industry TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    detected_language TEXT NOT NULL DEFAULT 'en',
                    current_intent TEXT DEFAULT '',
                    current_confidence REAL DEFAULT 0.0,
                    avg_sentiment REAL DEFAULT 0.0,
                    escalation_reason TEXT DEFAULT '',
                    is_proactive INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS messages (
                    message_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    sender TEXT NOT NULL,
                    text TEXT NOT NULL,
                    language TEXT NOT NULL DEFAULT 'en',
                    intent TEXT DEFAULT '',
                    confidence REAL DEFAULT 0.0,
                    sentiment_score REAL DEFAULT 0.0,
                    anger_score REAL DEFAULT 0.0,
                    tone_used TEXT DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS handoffs (
                    handoff_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    customer_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    priority TEXT NOT NULL DEFAULT 'high',
                    assigned_agent TEXT DEFAULT '',
                    issue_classification TEXT NOT NULL,
                    confidence_score REAL NOT NULL,
                    confidence_breakdown_json TEXT NOT NULL DEFAULT '{}',
                    sentiment_summary_json TEXT NOT NULL DEFAULT '{}',
                    customer_profile_json TEXT NOT NULL DEFAULT '{}',
                    transcript_json TEXT NOT NULL DEFAULT '[]',
                    suggested_resolution TEXT NOT NULL,
                    draft_agent_reply TEXT NOT NULL DEFAULT '',
                    resolution_notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS proactive_alerts (
                    alert_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    issue_type TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'medium',
                    language TEXT NOT NULL DEFAULT 'en',
                    outreach_message TEXT NOT NULL,
                    conversation_id TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'detected',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS surveys (
                    survey_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    customer_id TEXT NOT NULL,
                    csat_score INTEGER NOT NULL,
                    resolved_confirmed INTEGER NOT NULL DEFAULT 1,
                    comment TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS feedback_records (
                    feedback_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    user_text TEXT NOT NULL,
                    predicted_intent TEXT NOT NULL,
                    corrected_intent TEXT NOT NULL,
                    csat_score INTEGER NOT NULL,
                    used_in_training INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_keys (
                    key_id TEXT PRIMARY KEY,
                    key_prefix TEXT NOT NULL,
                    key_hash TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('customer', 'agent', 'admin')),
                    scopes_json TEXT NOT NULL DEFAULT '[]',
                    customer_id TEXT DEFAULT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT DEFAULT NULL,
                    revoked_at TEXT DEFAULT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_api_keys_customer ON api_keys(customer_id);
                """
            )

    def seed_if_empty(self) -> None:
        export_training_artifacts()
        with self.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM customers").fetchone()
            if row and row["cnt"] > 0:
                return
            self._insert_seed_customers(conn)

    def _insert_seed_customers(self, conn: sqlite3.Connection) -> None:
        for cust in SEED_CUSTOMERS:
            conn.execute(
                """
                INSERT INTO customers (
                    customer_id, name, email, industry, tier, preferred_language,
                    lifetime_value, previous_interactions_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cust["customer_id"],
                    cust["name"],
                    cust["email"],
                    cust["industry"],
                    cust["tier"],
                    cust["preferred_language"],
                    cust["lifetime_value"],
                    json.dumps(cust["previous_interactions"]),
                ),
            )
            for rec in cust["records"]:
                conn.execute(
                    """
                    INSERT INTO customer_records (
                        record_id, customer_id, record_type, title, amount,
                        status, eta, payment_status, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rec["record_id"],
                        cust["customer_id"],
                        rec["record_type"],
                        rec["title"],
                        rec["amount"],
                        rec["status"],
                        rec["eta"],
                        rec["payment_status"],
                        json.dumps(rec["metadata"]),
                    ),
                )

    def reset_demo_data(self) -> None:
        """Clear runtime conversations/alerts/handoffs/surveys and re-seed initial customers."""
        export_training_artifacts()
        with self.connect() as conn:
            conn.executescript(
                """
                DELETE FROM feedback_records;
                DELETE FROM surveys;
                DELETE FROM proactive_alerts;
                DELETE FROM handoffs;
                DELETE FROM messages;
                DELETE FROM conversations;
                DELETE FROM customer_records;
                DELETE FROM customers;
                """
            )
            self._insert_seed_customers(conn)

    # --- Customers & Records ---
    def list_customers(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM customers ORDER BY customer_id").fetchall()
            return [self._hydrate_customer(conn, r) for r in rows]

    def get_customer(self, customer_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM customers WHERE customer_id = ?", (customer_id,)
            ).fetchone()
            if not row:
                return None
            return self._hydrate_customer(conn, row)

    def _hydrate_customer(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        records = conn.execute(
            "SELECT * FROM customer_records WHERE customer_id = ? ORDER BY record_id DESC",
            (row["customer_id"],),
        ).fetchall()
        return {
            "customer_id": row["customer_id"],
            "name": row["name"],
            "email": row["email"],
            "industry": row["industry"],
            "tier": row["tier"],
            "preferred_language": row["preferred_language"],
            "lifetime_value": row["lifetime_value"],
            "previous_interactions": json.loads(row["previous_interactions_json"]),
            "records": [
                {
                    "record_id": rec["record_id"],
                    "record_type": rec["record_type"],
                    "title": rec["title"],
                    "amount": rec["amount"],
                    "status": rec["status"],
                    "eta": rec["eta"],
                    "payment_status": rec["payment_status"],
                    "metadata": json.loads(rec["metadata_json"]),
                }
                for rec in records
            ],
        }

    def update_record_status(
        self,
        record_id: str,
        status: str,
        eta: str | None = None,
        payment_status: str | None = None,
        metadata_patch: dict[str, Any] | None = None,
    ) -> None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM customer_records WHERE record_id = ?", (record_id,)
            ).fetchone()
            if not row:
                return
            meta = json.loads(row["metadata_json"])
            if metadata_patch:
                meta.update(metadata_patch)
            conn.execute(
                """
                UPDATE customer_records
                SET status = ?, eta = ?, payment_status = ?, metadata_json = ?
                WHERE record_id = ?
                """,
                (
                    status,
                    eta if eta is not None else row["eta"],
                    payment_status if payment_status is not None else row["payment_status"],
                    json.dumps(meta),
                    record_id,
                ),
            )

    # --- Conversations & Messages ---
    def create_conversation(
        self,
        customer_id: str,
        industry: str,
        detected_language: str = "en",
        is_proactive: bool = False,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        cid = conversation_id or f"CONV-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO conversations (
                    conversation_id, customer_id, industry, status,
                    detected_language, is_proactive, created_at, updated_at
                ) VALUES (?, ?, ?, 'active', ?, ?, ?, ?)
                """,
                (cid, customer_id, industry, detected_language, int(is_proactive), now, now),
            )
        return self.get_conversation(cid)  # type: ignore[return-value]

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?", (conversation_id,)
            ).fetchone()
            if not row:
                return None
            msgs = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at, rowid",
                (conversation_id,),
            ).fetchall()
            data = dict(row)
            data["is_proactive"] = bool(data["is_proactive"])
            data["messages"] = [
                {
                    **dict(m),
                    "metadata": json.loads(m["metadata_json"]),
                }
                for m in msgs
            ]
            return data

    def list_conversations(self, customer_id: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if customer_id:
                rows = conn.execute(
                    "SELECT * FROM conversations WHERE customer_id = ? ORDER BY updated_at DESC",
                    (customer_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM conversations ORDER BY updated_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    def add_message(
        self,
        conversation_id: str,
        sender: str,
        text: str,
        language: str = "en",
        intent: str = "",
        confidence: float = 0.0,
        sentiment_score: float = 0.0,
        anger_score: float = 0.0,
        tone_used: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        mid = f"MSG-{uuid.uuid4().hex[:10].upper()}"
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (
                    message_id, conversation_id, sender, text, language,
                    intent, confidence, sentiment_score, anger_score, tone_used,
                    metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mid,
                    conversation_id,
                    sender,
                    text,
                    language,
                    intent,
                    confidence,
                    sentiment_score,
                    anger_score,
                    tone_used,
                    json.dumps(metadata or {}),
                    now,
                ),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
                (now, conversation_id),
            )
        return {
            "message_id": mid,
            "conversation_id": conversation_id,
            "sender": sender,
            "text": text,
            "language": language,
            "intent": intent,
            "confidence": confidence,
            "sentiment_score": sentiment_score,
            "anger_score": anger_score,
            "tone_used": tone_used,
            "metadata": metadata or {},
            "created_at": now,
        }

    def update_conversation_state(
        self,
        conversation_id: str,
        *,
        status: str | None = None,
        detected_language: str | None = None,
        current_intent: str | None = None,
        current_confidence: float | None = None,
        avg_sentiment: float | None = None,
        escalation_reason: str | None = None,
    ) -> None:
        fields: list[str] = ["updated_at = ?"]
        values: list[Any] = [utc_now()]
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if detected_language is not None:
            fields.append("detected_language = ?")
            values.append(detected_language)
        if current_intent is not None:
            fields.append("current_intent = ?")
            values.append(current_intent)
        if current_confidence is not None:
            fields.append("current_confidence = ?")
            values.append(current_confidence)
        if avg_sentiment is not None:
            fields.append("avg_sentiment = ?")
            values.append(avg_sentiment)
        if escalation_reason is not None:
            fields.append("escalation_reason = ?")
            values.append(escalation_reason)
        values.append(conversation_id)
        with self.connect() as conn:
            conn.execute(
                f"UPDATE conversations SET {', '.join(fields)} WHERE conversation_id = ?",
                tuple(values),
            )

    # --- Handoffs ---
    def create_handoff(self, payload: dict[str, Any]) -> dict[str, Any]:
        hid = f"HO-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO handoffs (
                    handoff_id, conversation_id, customer_id, status, priority,
                    assigned_agent, issue_classification, confidence_score,
                    confidence_breakdown_json, sentiment_summary_json,
                    customer_profile_json, transcript_json, suggested_resolution,
                    draft_agent_reply, created_at, updated_at
                ) VALUES (?, ?, ?, 'pending', ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hid,
                    payload["conversation_id"],
                    payload["customer_id"],
                    payload.get("priority", "high"),
                    payload["issue_classification"],
                    payload["confidence_score"],
                    json.dumps(payload.get("confidence_breakdown", {})),
                    json.dumps(payload.get("sentiment_summary", {})),
                    json.dumps(payload.get("customer_profile", {})),
                    json.dumps(payload.get("transcript", [])),
                    payload["suggested_resolution"],
                    payload.get("draft_agent_reply", ""),
                    now,
                    now,
                ),
            )
        return self.get_handoff(hid)  # type: ignore[return-value]

    def get_handoff(self, handoff_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM handoffs WHERE handoff_id = ?", (handoff_id,)
            ).fetchone()
            return self._hydrate_handoff(row) if row else None

    def get_handoff_by_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM handoffs WHERE conversation_id = ? ORDER BY created_at DESC LIMIT 1",
                (conversation_id,),
            ).fetchone()
            return self._hydrate_handoff(row) if row else None

    def list_handoffs(self, status: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM handoffs WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM handoffs ORDER BY created_at DESC"
                ).fetchall()
            return [self._hydrate_handoff(r) for r in rows]

    def update_handoff(
        self,
        handoff_id: str,
        *,
        status: str | None = None,
        assigned_agent: str | None = None,
        resolution_notes: str | None = None,
        transcript: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        fields: list[str] = ["updated_at = ?"]
        values: list[Any] = [utc_now()]
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if assigned_agent is not None:
            fields.append("assigned_agent = ?")
            values.append(assigned_agent)
        if resolution_notes is not None:
            fields.append("resolution_notes = ?")
            values.append(resolution_notes)
        if transcript is not None:
            fields.append("transcript_json = ?")
            values.append(json.dumps(transcript))
        values.append(handoff_id)
        with self.connect() as conn:
            conn.execute(
                f"UPDATE handoffs SET {', '.join(fields)} WHERE handoff_id = ?",
                tuple(values),
            )
        return self.get_handoff(handoff_id)

    def _hydrate_handoff(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "handoff_id": row["handoff_id"],
            "conversation_id": row["conversation_id"],
            "customer_id": row["customer_id"],
            "status": row["status"],
            "priority": row["priority"],
            "assigned_agent": row["assigned_agent"],
            "issue_classification": row["issue_classification"],
            "confidence_score": row["confidence_score"],
            "confidence_breakdown": json.loads(row["confidence_breakdown_json"]),
            "sentiment_summary": json.loads(row["sentiment_summary_json"]),
            "customer_profile": json.loads(row["customer_profile_json"]),
            "transcript": json.loads(row["transcript_json"]),
            "suggested_resolution": row["suggested_resolution"],
            "draft_agent_reply": row["draft_agent_reply"],
            "resolution_notes": row["resolution_notes"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # --- Proactive Alerts ---
    def create_proactive_alert(
        self,
        customer_id: str,
        record_id: str,
        issue_type: str,
        severity: str,
        language: str,
        outreach_message: str,
        conversation_id: str = "",
        status: str = "sent",
    ) -> dict[str, Any]:
        aid = f"ALRT-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM proactive_alerts WHERE customer_id = ? AND record_id = ? AND issue_type = ?",
                (customer_id, record_id, issue_type),
            ).fetchone()
            if existing:
                return dict(existing)
            conn.execute(
                """
                INSERT INTO proactive_alerts (
                    alert_id, customer_id, record_id, issue_type, severity,
                    language, outreach_message, conversation_id, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (aid, customer_id, record_id, issue_type, severity, language, outreach_message, conversation_id, status, now),
            )
            row = conn.execute(
                "SELECT * FROM proactive_alerts WHERE alert_id = ?", (aid,)
            ).fetchone()
            return dict(row)

    def list_proactive_alerts(self, customer_id: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if customer_id:
                rows = conn.execute(
                    "SELECT * FROM proactive_alerts WHERE customer_id = ? ORDER BY created_at DESC",
                    (customer_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM proactive_alerts ORDER BY created_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    # --- Surveys & Feedback ---
    def save_survey(
        self,
        conversation_id: str,
        customer_id: str,
        csat_score: int,
        resolved_confirmed: bool,
        comment: str = "",
    ) -> dict[str, Any]:
        sid = f"SRV-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO surveys (
                    survey_id, conversation_id, customer_id, csat_score,
                    resolved_confirmed, comment, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (sid, conversation_id, customer_id, csat_score, int(resolved_confirmed), comment, now),
            )
            row = conn.execute("SELECT * FROM surveys WHERE survey_id = ?", (sid,)).fetchone()
            res = dict(row)
            res["resolved_confirmed"] = bool(res["resolved_confirmed"])
            return res

    def add_feedback_record(
        self,
        conversation_id: str,
        user_text: str,
        predicted_intent: str,
        corrected_intent: str,
        csat_score: int,
    ) -> dict[str, Any]:
        fid = f"FB-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO feedback_records (
                    feedback_id, conversation_id, user_text, predicted_intent,
                    corrected_intent, csat_score, used_in_training, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (fid, conversation_id, user_text, predicted_intent, corrected_intent, csat_score, now),
            )
            row = conn.execute(
                "SELECT * FROM feedback_records WHERE feedback_id = ?", (fid,)
            ).fetchone()
            return dict(row)

    def list_feedback_records(self, unused_only: bool = False) -> list[dict[str, Any]]:
        with self.connect() as conn:
            query = "SELECT * FROM feedback_records"
            if unused_only:
                query += " WHERE used_in_training = 0"
            query += " ORDER BY created_at DESC"
            return [dict(r) for r in conn.execute(query).fetchall()]

    def mark_feedback_trained(self, feedback_ids: list[str]) -> None:
        if not feedback_ids:
            return
        placeholders = ",".join("?" for _ in feedback_ids)
        with self.connect() as conn:
            conn.execute(
                f"UPDATE feedback_records SET used_in_training = 1 WHERE feedback_id IN ({placeholders})",
                tuple(feedback_ids),
            )

    def get_analytics_summary(self) -> dict[str, Any]:
        with self.connect() as conn:
            total_convs = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            resolved_auto = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE status = 'resolved_auto'"
            ).fetchone()[0]
            escalated = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE status IN ('escalated', 'agent_resolved')"
            ).fetchone()[0]
            pending_handoffs = conn.execute(
                "SELECT COUNT(*) FROM handoffs WHERE status = 'pending'"
            ).fetchone()[0]
            proactive_count = conn.execute("SELECT COUNT(*) FROM proactive_alerts").fetchone()[0]
            avg_csat_row = conn.execute(
                "SELECT AVG(csat_score), COUNT(*) FROM surveys"
            ).fetchone()
            feedback_total = conn.execute("SELECT COUNT(*) FROM feedback_records").fetchone()[0]
            feedback_pending = conn.execute(
                "SELECT COUNT(*) FROM feedback_records WHERE used_in_training = 0"
            ).fetchone()[0]
            lang_rows = conn.execute(
                "SELECT detected_language, COUNT(*) AS cnt FROM conversations GROUP BY detected_language"
            ).fetchall()
            industry_rows = conn.execute(
                "SELECT industry, COUNT(*) AS cnt FROM conversations GROUP BY industry"
            ).fetchall()

            return {
                "total_conversations": total_convs,
                "autonomous_resolved": resolved_auto,
                "escalated_conversations": escalated,
                "autonomous_resolution_rate": round((resolved_auto / total_convs) * 100, 1) if total_convs else 0.0,
                "pending_handoffs": pending_handoffs,
                "proactive_outreach_count": proactive_count,
                "avg_csat": round(float(avg_csat_row[0]), 2) if avg_csat_row[0] is not None else None,
                "survey_count": avg_csat_row[1],
                "feedback_total": feedback_total,
                "feedback_pending_retrain": feedback_pending,
                "languages": {r["detected_language"]: r["cnt"] for r in lang_rows},
                "industries": {r["industry"]: r["cnt"] for r in industry_rows},
            }

    # --- API Keys ---
    def _hydrate_api_key(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "key_id": row["key_id"],
            "key_prefix": row["key_prefix"],
            "name": row["name"],
            "role": row["role"],
            "scopes": json.loads(row["scopes_json"]),
            "customer_id": row["customer_id"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
            "last_used_at": row["last_used_at"],
            "revoked_at": row["revoked_at"],
        }

    def create_api_key(
        self,
        *,
        name: str,
        role: str,
        scopes: list[str] | tuple[str, ...] | None = None,
        customer_id: str | None = None,
        raw_key: str | None = None,
        pepper: str = "",
    ) -> dict[str, Any]:
        """Create and persist a hashed API key, returning the plaintext key once."""
        if role not in ("customer", "agent", "admin"):
            raise ValueError(f"Invalid API key role: {role}")
        if role == "customer":
            if not customer_id or not self.get_customer(customer_id):
                raise ValueError(f"Customer {customer_id} not found")
        elif customer_id is not None:
            raise ValueError("customer_id is only allowed for customer-role API keys")

        if raw_key is not None:
            plaintext = raw_key.strip()
            if not plaintext:
                raise ValueError("API key must not be empty")
        else:
            plaintext = f"rai_{role[:3]}_{secrets.token_urlsafe(32)}"

        key_id = f"KEY-{uuid.uuid4().hex[:8].upper()}"
        key_prefix = plaintext[:14]
        key_hash = hash_api_key(plaintext, pepper=pepper)
        scopes_json = json.dumps(list(scopes) if scopes is not None else [])
        now = utc_now()

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO api_keys (
                    key_id, key_prefix, key_hash, name, role,
                    scopes_json, customer_id, is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (key_id, key_prefix, key_hash, name, role, scopes_json, customer_id, now),
            )
            row = conn.execute(
                "SELECT * FROM api_keys WHERE key_id = ?", (key_id,)
            ).fetchone()
            assert row is not None
            hydrated = self._hydrate_api_key(row)
        return {**hydrated, "api_key": plaintext}

    def authenticate_api_key(self, raw_key: str, *, pepper: str = "") -> dict[str, Any] | None:
        """Verify a raw API key against active stored hashes using constant-time comparison."""
        cleaned = raw_key.strip()
        if not cleaned:
            return None
        candidate_hash = hash_api_key(cleaned, pepper=pepper)
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM api_keys WHERE key_hash = ?", (candidate_hash,)
            ).fetchone()
            if not row:
                return None
            if not hmac.compare_digest(row["key_hash"], candidate_hash):
                return None
            if not bool(row["is_active"]) or row["revoked_at"] is not None:
                return None
            now = utc_now()
            conn.execute(
                "UPDATE api_keys SET last_used_at = ? WHERE key_id = ?",
                (now, row["key_id"]),
            )
            hydrated = self._hydrate_api_key(row)
            hydrated["last_used_at"] = now
            return hydrated

    def list_api_keys(self, *, include_revoked: bool = True) -> list[dict[str, Any]]:
        """List stored API key metadata without key hashes."""
        with self.connect() as conn:
            query = "SELECT * FROM api_keys"
            if not include_revoked:
                query += " WHERE is_active = 1 AND revoked_at IS NULL"
            query += " ORDER BY created_at DESC, rowid DESC"
            rows = conn.execute(query).fetchall()
            return [self._hydrate_api_key(r) for r in rows]

    def get_api_key(self, key_id: str) -> dict[str, Any] | None:
        """Fetch metadata for a single API key by key_id."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM api_keys WHERE key_id = ?", (key_id,)
            ).fetchone()
            return self._hydrate_api_key(row) if row else None

    def revoke_api_key(self, key_id: str) -> dict[str, Any] | None:
        """Soft-revoke an API key by marking it inactive and setting revoked_at."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM api_keys WHERE key_id = ?", (key_id,)
            ).fetchone()
            if not row:
                return None
            now = utc_now()
            conn.execute(
                """
                UPDATE api_keys
                SET is_active = 0, revoked_at = COALESCE(revoked_at, ?)
                WHERE key_id = ?
                """,
                (now, key_id),
            )
        return self.get_api_key(key_id)

    def ensure_bootstrap_keys(
        self,
        *,
        pepper: str = "",
        admin_key: str = "",
        agent_key: str = "",
        customer_key: str = "",
        customer_id: str = "CUST-101",
    ) -> dict[str, str]:
        """Idempotently seed configured bootstrap API keys or generate one initial local admin key."""
        seeded: dict[str, str] = {}
        entries: list[tuple[str, str, str, str | None]] = [
            ("admin", "bootstrap-admin", admin_key.strip(), None),
            ("agent", "bootstrap-agent", agent_key.strip(), None),
            ("customer", "bootstrap-customer", customer_key.strip(), customer_id),
        ]

        for role, name, raw, cid in entries:
            if not raw:
                continue
            key_hash = hash_api_key(raw, pepper=pepper)
            with self.connect() as conn:
                existing = conn.execute(
                    "SELECT key_id FROM api_keys WHERE key_hash = ?", (key_hash,)
                ).fetchone()
            if existing:
                continue
            created = self.create_api_key(
                name=name,
                role=role,
                customer_id=cid,
                raw_key=raw,
                pepper=pepper,
            )
            seeded[role] = created["key_id"]

        if not admin_key.strip():
            with self.connect() as conn:
                active_admin = conn.execute(
                    "SELECT 1 FROM api_keys WHERE role = 'admin' AND is_active = 1 AND revoked_at IS NULL LIMIT 1"
                ).fetchone()
            if not active_admin:
                generated = self.create_api_key(
                    name="bootstrap-admin",
                    role="admin",
                    pepper=pepper,
                )
                seeded["admin"] = generated["key_id"]
                logging.getLogger("resolveai.api").warning(
                    "Generated one-time bootstrap admin API key (%s): %s",
                    generated["key_id"],
                    generated["api_key"],
                )

        return seeded
