"""Comprehensive Phase 3 data integrity tests covering DATA-01 through DATA-05."""

from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from api.app import create_app
from config import SETTINGS
from db.database import DatabaseConflictError, SupportDatabase
from ml.language import detect_language, localize


class DataIntegrityTests(unittest.TestCase):
    """Verification suite for SQLite hardening, CRUD APIs, settings persistence, and domain integrity."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="data_integrity_"))
        self.db_path = self.tmp_dir / "test_integrity.db"
        self.model_path = self.tmp_dir / "intent_pipeline.joblib"
        self.app = create_app(
            db_path=str(self.db_path),
            confidence_threshold=0.65,
            model_path=str(self.model_path),
            enable_demo_endpoints=True,
            rate_limit_overrides={"default": 500, "chat": 500, "retrain": 50},
        )
        self.db: SupportDatabase = self.app.state.db
        self.admin_key = self.db.create_api_key(
            name="integrity-admin",
            role="admin",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]
        self.cust101_key = self.db.create_api_key(
            name="integrity-cust101",
            role="customer",
            customer_id="CUST-101",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]
        self.client = TestClient(self.app)
        self.client.headers.update({"X-API-Key": self.admin_key})

    def tearDown(self) -> None:
        self.client.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # --- DATA-01: SQLite PRAGMAs, Indexes, Brownfield Migration, Rollback & Concurrency ---
    def test_data01_sqlite_pragmas_and_all_17_indexes(self) -> None:
        with self.db.connect() as conn:
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
            synchronous = conn.execute("PRAGMA synchronous").fetchone()[0]
            foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
            indexes = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'index'"
                ).fetchall()
            }

        self.assertEqual(str(journal_mode).lower(), "wal")
        self.assertEqual(busy_timeout, 5000)
        self.assertEqual(synchronous, 1)
        self.assertEqual(foreign_keys, 1)

        expected_indexes = {
            "idx_customer_records_customer",
            "idx_conversations_customer",
            "idx_conversations_status",
            "idx_messages_conversation",
            "idx_handoffs_conversation",
            "idx_handoffs_status",
            "idx_handoffs_customer",
            "idx_proactive_alerts_customer",
            "idx_proactive_alerts_lookup",
            "idx_surveys_conversation_unique",
            "idx_surveys_customer",
            "idx_feedback_unused",
            "idx_feedback_conversation",
            "idx_api_keys_customer",
            "idx_kb_docs_industry",
            "idx_kb_docs_intent",
            "idx_workflow_exec_lookup",
        }
        missing = expected_indexes - indexes
        self.assertEqual(missing, set(), f"Missing indexes: {missing}")

    def test_data01_brownfield_survey_dedup_on_init(self) -> None:
        legacy_path = self.tmp_dir / "legacy_brownfield.db"
        conn = sqlite3.connect(str(legacy_path))
        conn.executescript(
            """
            CREATE TABLE customers (
                customer_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                industry TEXT NOT NULL,
                tier TEXT NOT NULL,
                preferred_language TEXT NOT NULL DEFAULT 'en',
                lifetime_value REAL NOT NULL DEFAULT 0,
                previous_interactions_json TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE conversations (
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
                updated_at TEXT NOT NULL
            );
            CREATE TABLE surveys (
                survey_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                customer_id TEXT NOT NULL,
                csat_score INTEGER NOT NULL,
                resolved_confirmed INTEGER NOT NULL DEFAULT 1,
                comment TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            INSERT INTO customers VALUES ('CUST-L1', 'Legacy User', 'legacy@example.in', 'ecommerce', 'Standard', 'en', 100.0, '[]');
            INSERT INTO conversations VALUES ('CONV-L1', 'CUST-L1', 'ecommerce', 'resolved_auto', 'en', 'order_tracking_delay', 0.9, 0.2, '', 0, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00');
            INSERT INTO surveys VALUES ('SRV-OLD-1', 'CONV-L1', 'CUST-L1', 5, 1, 'first', '2026-01-01T00:01:00+00:00');
            INSERT INTO surveys VALUES ('SRV-OLD-2', 'CONV-L1', 'CUST-L1', 2, 0, 'duplicate', '2026-01-01T00:02:00+00:00');
            """
        )
        conn.commit()
        conn.close()

        migrated_db = SupportDatabase(legacy_path)
        with migrated_db.connect() as mconn:
            rows = mconn.execute(
                "SELECT survey_id, comment FROM surveys WHERE conversation_id = 'CONV-L1'"
            ).fetchall()
            idx = mconn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name = 'idx_surveys_conversation_unique'"
            ).fetchone()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["survey_id"], "SRV-OLD-1")
        self.assertIsNotNone(idx)
        self.assertGreater(len(migrated_db.list_kb_docs()), 0)
        self.assertGreater(len(migrated_db.list_workflows()), 0)

    def test_data01_nested_savepoint_and_reset_rollback(self) -> None:
        conv = self.db.create_conversation("CUST-101", "ecommerce")
        conv_id = conv["conversation_id"]

        # Outer commits, inner savepoint catches its own rollback cleanly
        with self.db.transaction():
            self.db.add_message(conv_id, "customer", "outer msg kept", language="en")
            with self.assertRaises(RuntimeError):
                with self.db.transaction():
                    self.db.add_message(conv_id, "bot", "inner msg rolled back", language="en")
                    raise RuntimeError("inner failure")

        after_partial = self.db.get_conversation(conv_id)
        assert after_partial is not None
        self.assertEqual([m["text"] for m in after_partial["messages"]], ["outer msg kept"])

        # Outer rollback around reset_demo_data restores prior conversations
        with self.assertRaises(RuntimeError):
            with self.db.transaction():
                self.db.reset_demo_data()
                self.assertIsNone(self.db.get_conversation(conv_id))
                raise RuntimeError("abort reset")

        restored = self.db.get_conversation(conv_id)
        self.assertIsNotNone(restored)
        self.assertEqual(len(restored["messages"]), 1)

    def test_data01_mid_orchestration_failure_rollback(self) -> None:
        before_convs = len(self.db.list_conversations("CUST-101"))
        before_ord = self.db.get_customer_record("CUST-101", "ORD-1002")
        assert before_ord is not None
        self.assertEqual(before_ord["status"], "DELAYED_IN_TRANSIT")

        with patch.object(
            self.app.state.orchestrator.adapter,
            "polish_response",
            side_effect=RuntimeError("boom after workflow mutation"),
        ):
            with TestClient(self.app, raise_server_exceptions=False) as err_client:
                resp = err_client.post(
                    "/api/v1/chat",
                    headers={"X-API-Key": self.admin_key},
                    json={"customer_id": "CUST-101", "message": "where is my order 1002?"},
                )
                self.assertEqual(resp.status_code, 500)

        self.assertEqual(len(self.db.list_conversations("CUST-101")), before_convs)
        after_ord = self.db.get_customer_record("CUST-101", "ORD-1002")
        assert after_ord is not None
        self.assertEqual(after_ord["status"], "DELAYED_IN_TRANSIT")
        self.assertNotIn("courtesy_credit_inr", after_ord["metadata"])
        with self.db.connect() as conn:
            wf_exec_count = conn.execute("SELECT COUNT(*) FROM workflow_executions").fetchone()[0]
        self.assertEqual(wf_exec_count, 0)

    def test_data01_concurrent_sqlite_writes(self) -> None:
        def _send_chat(idx: int) -> tuple[int, str]:
            with TestClient(self.app) as thread_client:
                resp = thread_client.post(
                    "/api/v1/chat",
                    headers={"X-API-Key": self.admin_key},
                    json={
                        "customer_id": "CUST-101",
                        "message": f"where is my package order 1002 check {idx}",
                    },
                )
                return resp.status_code, resp.json().get("conversation_id", "")

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(_send_chat, range(12)))

        self.assertEqual(len(results), 12)
        for status_code, cid in results:
            self.assertEqual(status_code, 200)
            self.assertTrue(cid.startswith("CONV-"))
        self.assertEqual(len({cid for _, cid in results}), 12)

    # --- DATA-02: Customer & Customer Record CRUD, Cascades & API Key Revocation ---
    def test_data02_customer_and_record_crud_cascade_and_key_revocation(self) -> None:
        create_payload = {
            "customer_id": "CUST-901",
            "name": "Meera Nair",
            "email": "meera.nair@example.in",
            "industry": "ecommerce",
            "tier": "Plus",
            "preferred_language": "en",
            "lifetime_value": 24500.0,
            "previous_interactions": ["2026-11-10: Ordered monitor"],
            "records": [
                {
                    "record_id": "ORD-9010",
                    "record_type": "order",
                    "title": "4K USB-C Monitor",
                    "amount": 18500.0,
                    "status": "DELAYED_IN_TRANSIT",
                    "eta": "Delayed 2 days",
                    "payment_status": "PAID_UPI",
                }
            ],
        }
        created = self.client.post("/api/v1/customers", json=create_payload)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["customer_id"], "CUST-901")

        dup_cust = self.client.post("/api/v1/customers", json=create_payload)
        self.assertEqual(dup_cust.status_code, 409)
        self.assertEqual(dup_cust.json()["error"]["code"], "CONFLICT")

        patched = self.client.patch(
            "/api/v1/customers/CUST-901",
            json={"tier": "VIP", "lifetime_value": 30000.0},
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["tier"], "VIP")
        self.assertEqual(
            self.client.patch("/api/v1/customers/CUST-NOPE", json={"tier": "VIP"}).status_code,
            404,
        )

        # Records CRUD
        recs = self.client.get("/api/v1/customers/CUST-901/records")
        self.assertEqual(recs.status_code, 200)
        self.assertEqual(recs.json()["total"], 1)

        # Cross-customer 403 and admin missing 404
        self.assertEqual(
            self.client.get(
                "/api/v1/customers/CUST-901/records",
                headers={"X-API-Key": self.cust101_key},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/customers/CUST-NOPE/records").status_code,
            404,
        )

        rec_payload = {
            "record_id": "ORD-9011",
            "record_type": "order",
            "title": "Laptop Sleeve",
            "amount": 999.0,
            "status": "DELIVERED",
        }
        rec_created = self.client.post("/api/v1/customers/CUST-901/records", json=rec_payload)
        self.assertEqual(rec_created.status_code, 201)
        self.assertEqual(
            self.client.post("/api/v1/customers/CUST-901/records", json=rec_payload).status_code,
            409,
        )
        self.assertEqual(
            self.client.post("/api/v1/customers/CUST-NOPE/records", json=rec_payload).status_code,
            404,
        )

        rec_patched = self.client.patch(
            "/api/v1/customers/CUST-901/records/ORD-9011",
            json={"status": "RETURN_REQUESTED", "amount": 999.0},
        )
        self.assertEqual(rec_patched.status_code, 200)
        self.assertEqual(rec_patched.json()["status"], "RETURN_REQUESTED")
        self.assertEqual(
            self.client.patch(
                "/api/v1/customers/CUST-901/records/ORD-MISSING",
                json={"status": "DELIVERED"},
            ).status_code,
            404,
        )

        # Create customer-scoped API key, run chat (creates workflow_executions) and survey (creates feedback_records)
        cust_key_resp = self.client.post(
            "/api/v1/keys",
            json={"name": "meera-portal", "role": "customer", "customer_id": "CUST-901"},
        )
        self.assertEqual(cust_key_resp.status_code, 201)
        meera_key = cust_key_resp.json()["api_key"]

        chat_resp = self.client.post(
            "/api/v1/chat",
            headers={"X-API-Key": meera_key},
            json={"customer_id": "CUST-901", "message": "where is my order ORD-9010?"},
        )
        self.assertEqual(chat_resp.status_code, 200)
        conv_id = chat_resp.json()["conversation_id"]

        srv_resp = self.client.post(
            "/api/v1/surveys",
            headers={"X-API-Key": meera_key},
            json={
                "conversation_id": conv_id,
                "csat_score": 5,
                "resolved_confirmed": True,
                "comment": "Awesome",
            },
        )
        self.assertEqual(srv_resp.status_code, 200)
        self.assertIsNotNone(srv_resp.json()["feedback_recorded"])

        # Delete customer -> cascades & revokes customer API key
        deleted = self.client.delete("/api/v1/customers/CUST-901")
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()["deleted"])
        self.assertEqual(self.client.delete("/api/v1/customers/CUST-901").status_code, 404)

        with self.db.connect() as conn:
            fb_cnt = conn.execute(
                "SELECT COUNT(*) FROM feedback_records WHERE conversation_id = ?",
                (conv_id,),
            ).fetchone()[0]
            wf_cnt = conn.execute(
                "SELECT COUNT(*) FROM workflow_executions WHERE conversation_id = ?",
                (conv_id,),
            ).fetchone()[0]
            conv_cnt = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE customer_id = 'CUST-901'"
            ).fetchone()[0]
        self.assertEqual(fb_cnt, 0)
        self.assertEqual(wf_cnt, 0)
        self.assertEqual(conv_cnt, 0)

        # Deleted customer's API key must return 401
        self.assertEqual(
            self.client.get(
                "/api/v1/customers/CUST-101",
                headers={"X-API-Key": meera_key},
            ).status_code,
            401,
        )

    # --- DATA-03: KB Docs & Workflows CRUD, Live RAG Reload, Empty-KB Guard & Demo Reset ---
    def test_data03_kb_and_workflow_crud_live_rag_empty_kb_and_reset(self) -> None:
        # Persist a custom setting first to prove demo/reset preserves system_settings
        self.assertEqual(
            self.client.patch("/api/v1/settings", json={"confidence_threshold": 0.72}).status_code,
            200,
        )

        # Create KB doc & verify immediate live RAG availability in /api/v1/chat
        kb_payload = {
            "doc_id": "DOC-ZETA-99",
            "industry": "ecommerce",
            "intent": "order_tracking_delay",
            "title": "Zeta Quantum Drone Courier Compensation",
            "content": "Zeta quantum drone shipments qualify for instant ₹500 BharatKart Pay voucher compensation.",
        }
        kb_create = self.client.post("/api/v1/kb/docs", json=kb_payload)
        self.assertEqual(kb_create.status_code, 201)
        self.assertEqual(self.client.post("/api/v1/kb/docs", json=kb_payload).status_code, 409)
        self.assertEqual(self.client.get("/api/v1/kb/docs/DOC-ZETA-99").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/kb/docs/DOC-MISSING").status_code, 404)

        kb_put = self.client.put(
            "/api/v1/kb/docs/DOC-ZETA-99",
            json={
                "industry": "ecommerce",
                "intent": "order_tracking_delay",
                "title": "Zeta Quantum Drone Courier Policy v2",
                "content": "Zeta quantum drone delayed parcels receive immediate ₹500 voucher.",
            },
        )
        self.assertEqual(kb_put.status_code, 200)
        self.assertEqual(
            self.client.put(
                "/api/v1/kb/docs/DOC-MISSING",
                json={
                    "industry": "ecommerce",
                    "intent": "order_tracking_delay",
                    "title": "Missing",
                    "content": "Missing",
                },
            ).status_code,
            404,
        )

        chat_live_kb = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-101",
                "message": "zeta quantum drone courier delayed package where is my order",
            },
        )
        self.assertEqual(chat_live_kb.status_code, 200)
        rag_ids = [d["doc_id"] for d in chat_live_kb.json()["rag_docs"]]
        self.assertIn("DOC-ZETA-99", rag_ids)

        # Delete ALL KB docs -> /api/v1/chat must not crash
        for doc in self.db.list_kb_docs():
            del_res = self.client.delete(f"/api/v1/kb/docs/{doc['doc_id']}")
            self.assertEqual(del_res.status_code, 200)
        self.assertEqual(self.client.delete("/api/v1/kb/docs/DOC-ZETA-99").status_code, 404)

        chat_empty_kb = self.client.post(
            "/api/v1/chat",
            json={"customer_id": "CUST-101", "message": "where is my order 1002"},
        )
        self.assertEqual(chat_empty_kb.status_code, 200)
        self.assertEqual(chat_empty_kb.json()["rag_docs"], [])

        # Workflows CRUD & live scorer/handoff sync
        wf_payload = {
            "intent": "custom_warranty_claim",
            "workflow_id": "WF-CUST-WARR-01",
            "autonomous_eligible": True,
            "risk_level": "low",
            "steps": ["Verify invoice", "Approve warranty"],
        }
        self.assertEqual(self.client.post("/api/v1/workflows", json=wf_payload).status_code, 201)
        self.assertEqual(self.client.post("/api/v1/workflows", json=wf_payload).status_code, 409)
        self.assertEqual(self.client.get("/api/v1/workflows/custom_warranty_claim").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/workflows/nonexistent_wf").status_code, 404)

        # Demo reset restores seeded kb_docs & workflows while keeping api_keys and system_settings
        reset_resp = self.client.post("/api/v1/demo/reset", json={})
        self.assertEqual(reset_resp.status_code, 200)
        self.assertGreaterEqual(len(self.db.list_kb_docs()), 11)
        self.assertGreaterEqual(len(self.app.state.orchestrator.rag.docs), 11)
        self.assertEqual(self.db.get_setting("confidence_threshold"), 0.72)

        # Updating order_tracking_delay workflow to non-autonomous immediately escalates & updates handoff SOP
        wf_put = self.client.put(
            "/api/v1/workflows/order_tracking_delay",
            json={
                "workflow_id": "WF-EC-TRACK-01",
                "autonomous_eligible": False,
                "risk_level": "critical",
                "steps": ["Manual warehouse audit", "Senior courier escalation"],
            },
        )
        self.assertEqual(wf_put.status_code, 200)
        esc_chat = self.client.post(
            "/api/v1/chat",
            json={"customer_id": "CUST-101", "message": "where is my order 1002?"},
        )
        self.assertEqual(esc_chat.status_code, 200)
        esc_body = esc_chat.json()
        self.assertEqual(esc_body["status"], "escalated")
        self.assertIn(
            "Manual warehouse audit -> Senior courier escalation",
            esc_body["handoff"]["suggested_resolution"],
        )

        self.assertEqual(
            self.client.delete("/api/v1/workflows/order_tracking_delay").status_code,
            200,
        )
        self.assertEqual(
            self.client.delete("/api/v1/workflows/order_tracking_delay").status_code,
            404,
        )

    # --- DATA-04: Settings Persistence Across Restart ---
    def test_data04_settings_persistence_across_restart(self) -> None:
        get_init = self.client.get("/api/v1/settings")
        self.assertEqual(get_init.status_code, 200)
        self.assertEqual(get_init.json()["confidence_threshold"], 0.65)

        # Clamping 0.30..0.95
        low = self.client.patch("/api/v1/settings", json={"confidence_threshold": 0.10})
        self.assertEqual(low.status_code, 200)
        self.assertEqual(low.json()["confidence_threshold"], 0.30)

        high = self.client.patch("/api/v1/settings", json={"confidence_threshold": 1.50})
        self.assertEqual(high.status_code, 200)
        self.assertEqual(high.json()["confidence_threshold"], 0.95)

        # Non-finite / invalid threshold -> 422
        bad_nan = self.client.patch(
            "/api/v1/settings",
            content=b'{"confidence_threshold": NaN}',
            headers={"Content-Type": "application/json", "X-API-Key": self.admin_key},
        )
        self.assertEqual(bad_nan.status_code, 422)

        # Persist via PATCH then POST /settings/threshold and verify across fresh app instance
        self.assertEqual(
            self.client.patch("/api/v1/settings", json={"confidence_threshold": 0.81}).status_code,
            200,
        )
        alias = self.client.post(
            "/api/v1/settings/threshold",
            json={"confidence_threshold": 0.77},
        )
        self.assertEqual(alias.status_code, 200)
        self.assertEqual(alias.json()["confidence_threshold"], 0.77)

        self.client.close()
        restarted_app = create_app(
            db_path=str(self.db_path),
            confidence_threshold=None,
            model_path=str(self.model_path),
            enable_demo_endpoints=True,
        )
        self.assertEqual(restarted_app.state.orchestrator.scorer.threshold, 0.77)
        with TestClient(restarted_app) as restarted_client:
            restarted_get = restarted_client.get(
                "/api/v1/settings",
                headers={"X-API-Key": self.admin_key},
            )
            self.assertEqual(restarted_get.status_code, 200)
            self.assertEqual(restarted_get.json()["confidence_threshold"], 0.77)

    # --- DATA-05: Domain Invariants ---
    def test_data05_survey_conflict_409(self) -> None:
        chat = self.client.post(
            "/api/v1/chat",
            json={"customer_id": "CUST-101", "message": "where is my order 1002?"},
        ).json()
        conv_id = chat["conversation_id"]

        payload = {
            "conversation_id": conv_id,
            "csat_score": 5,
            "resolved_confirmed": True,
            "comment": "Fast fix",
        }
        first = self.client.post("/api/v1/surveys", json=payload)
        self.assertEqual(first.status_code, 200)

        second = self.client.post("/api/v1/surveys", json=payload)
        self.assertEqual(second.status_code, 409)
        body = second.json()
        self.assertEqual(body["error"]["code"], "CONFLICT")
        self.assertEqual(body["error"]["request_id"], second.headers["x-request-id"])

    def test_data05_handoff_resolved_409_and_claimed_to_claimed(self) -> None:
        esc = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "Someone made an unauthorized IMPS transfer of ₹2,50,000, calling my lawyer!",
            },
        ).json()
        handoff_id = esc["handoff"]["handoff_id"]

        c1 = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/claim",
            json={"agent_name": "Agent Mia"},
        )
        self.assertEqual(c1.status_code, 200)
        self.assertEqual(c1.json()["handoff"]["status"], "claimed")

        # claimed -> claimed must still succeed
        c2 = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/claim",
            json={"agent_name": "Agent Leo"},
        )
        self.assertEqual(c2.status_code, 200)
        self.assertEqual(c2.json()["handoff"]["status"], "claimed")
        self.assertEqual(c2.json()["handoff"]["assigned_agent"], "Agent Leo")

        r1 = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/reply",
            json={
                "agent_name": "Agent Leo",
                "reply_text": "Checking wire logs.",
                "resolve_ticket": False,
            },
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["handoff"]["status"], "claimed")

        r2 = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/reply",
            json={
                "agent_name": "Agent Leo",
                "reply_text": "Account secured and reversal submitted.",
                "resolve_ticket": True,
                "resolution_notes": "Resolved safely.",
            },
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["handoff"]["status"], "resolved")

        # Claiming or replying to a resolved handoff must return 409 CONFLICT
        claim_resolved = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/claim",
            json={"agent_name": "Agent Mia"},
        )
        self.assertEqual(claim_resolved.status_code, 409)
        self.assertEqual(claim_resolved.json()["error"]["code"], "CONFLICT")

        reply_resolved = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/reply",
            json={
                "agent_name": "Agent Mia",
                "reply_text": "Reopening?",
                "resolve_ticket": False,
            },
        )
        self.assertEqual(reply_resolved.status_code, 409)
        self.assertEqual(reply_resolved.json()["error"]["code"], "CONFLICT")

    def test_data05_boundary_record_matching_ord_0987(self) -> None:
        resp_full = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-101",
                "message": "I received a damaged item in ORD-0987 and want a refund.",
            },
        )
        self.assertEqual(resp_full.status_code, 200)
        body_full = resp_full.json()
        self.assertEqual(body_full["workflow_result"]["record_id"], "ORD-0987")

        ord_0987 = self.db.get_customer_record("CUST-101", "ORD-0987")
        ord_1002 = self.db.get_customer_record("CUST-101", "ORD-1002")
        assert ord_0987 is not None and ord_1002 is not None
        self.assertEqual(ord_0987["status"], "REFUND_INITIATED")
        self.assertEqual(ord_1002["status"], "DELAYED_IN_TRANSIT")

        # Reset and test trailing numeric suffix ("order 0987")
        self.client.post("/api/v1/demo/reset", json={})
        resp_num = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-101",
                "message": "I want to return damaged order 0987 for refund",
            },
        )
        self.assertEqual(resp_num.status_code, 200)
        self.assertEqual(resp_num.json()["workflow_result"]["record_id"], "ORD-0987")

    def test_data05_workflow_idempotency_per_conversation(self) -> None:
        cust = self.db.get_customer("CUST-201")
        assert cust is not None
        conv1 = self.db.create_conversation("CUST-201", "telecom")
        conv2 = self.db.create_conversation("CUST-201", "telecom")

        wf = self.app.state.orchestrator.workflows
        first = wf.execute(
            intent="roaming_billing",
            customer=cust,
            language="en",
            user_text="roaming bill high on SUB-TL-551",
            conversation_id=conv1["conversation_id"],
        )
        rec_after_first = self.db.get_customer_record("CUST-201", "SUB-TL-551")
        assert rec_after_first is not None
        self.assertEqual(rec_after_first["metadata"]["roaming_overage"], 720.0)

        # Replay inside the same conversation must NOT re-apply 80% discount
        cust_refreshed = self.db.get_customer("CUST-201")
        assert cust_refreshed is not None
        second = wf.execute(
            intent="roaming_billing",
            customer=cust_refreshed,
            language="en",
            user_text="roaming bill high on SUB-TL-551",
            conversation_id=conv1["conversation_id"],
        )
        self.assertEqual(second["action_taken"], first["action_taken"])
        self.assertEqual(second["summary"], first["summary"])
        rec_after_replay = self.db.get_customer_record("CUST-201", "SUB-TL-551")
        assert rec_after_replay is not None
        self.assertEqual(rec_after_replay["metadata"]["roaming_overage"], 720.0)

        # Separate conversation executes independently
        third = wf.execute(
            intent="roaming_billing",
            customer=cust_refreshed,
            language="en",
            user_text="roaming bill high on SUB-TL-551",
            conversation_id=conv2["conversation_id"],
        )
        self.assertTrue(third["resolved"])
        rec_after_conv2 = self.db.get_customer_record("CUST-201", "SUB-TL-551")
        assert rec_after_conv2 is not None
        self.assertEqual(rec_after_conv2["metadata"]["roaming_overage"], 144.0)

    def test_data05_escalated_followup_all_7_languages(self) -> None:
        esc = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "Someone made an unauthorized IMPS transfer of ₹2,50,000, calling my lawyer!",
            },
        ).json()
        self.assertEqual(esc["status"], "escalated")
        conv_id = esc["conversation_id"]

        samples = {
            "en": "Please check the latest update on my case.",
            "hi": "मेरा ऑर्डर अभी तक नहीं आया है, कृपया मदद करें",
            "bn": "আমার অর্ডার এখনো আসেনি, দয়া করে দেখুন",
            "es": "¿Dónde está mi paquete por favor?",
            "fr": "Bonjour, où est mon colis s'il vous plaît ?",
            "de": "Hallo, wo bleibt mein Paket bitte?",
            "pt": "Olá, onde está meu pacote por favor?",
        }
        seen_replies: set[str] = set()
        for lang, msg in samples.items():
            detected, _ = detect_language(msg)
            self.assertEqual(detected, lang)
            resp = self.client.post(
                "/api/v1/chat",
                json={
                    "customer_id": "CUST-301",
                    "conversation_id": conv_id,
                    "message": msg,
                },
            )
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual(body["status"], "escalated")
            self.assertEqual(body["language"], lang)
            self.assertEqual(body["bot_message"]["text"], localize(lang, "escalated_followup"))
            seen_replies.add(body["bot_message"]["text"])
        self.assertEqual(len(seen_replies), 7)


if __name__ == "__main__":
    unittest.main()
