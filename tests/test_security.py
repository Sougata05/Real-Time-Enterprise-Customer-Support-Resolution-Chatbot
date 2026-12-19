"""Comprehensive security tests covering SEC-01 through SEC-06."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from api.app import create_app
from config import SETTINGS
from db.database import SupportDatabase
from services.event_bus import EventBus


class SecurityHardeningTests(unittest.TestCase):
    """Test suite verifying API key auth, RBAC, IDOR, PII masking, rate limits, and XSS fixes."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="sec_test_"))
        self.db_path = self.tmp_dir / "test_security.db"
        self.model_path = self.tmp_dir / "intent_pipeline.joblib"
        self.app = create_app(
            db_path=str(self.db_path),
            confidence_threshold=0.65,
            model_path=str(self.model_path),
            enable_demo_endpoints=True,
        )
        self.db: SupportDatabase = self.app.state.db
        self.admin_created = self.db.create_api_key(
            name="sec-admin",
            role="admin",
            pepper=SETTINGS.api_key_pepper,
        )
        self.agent_created = self.db.create_api_key(
            name="sec-agent",
            role="agent",
            pepper=SETTINGS.api_key_pepper,
        )
        self.cust101_created = self.db.create_api_key(
            name="sec-cust-101",
            role="customer",
            customer_id="CUST-101",
            pepper=SETTINGS.api_key_pepper,
        )
        self.cust201_created = self.db.create_api_key(
            name="sec-cust-201",
            role="customer",
            customer_id="CUST-201",
            pepper=SETTINGS.api_key_pepper,
        )
        self.admin_key = self.admin_created["api_key"]
        self.agent_key = self.agent_created["api_key"]
        self.cust101_key = self.cust101_created["api_key"]
        self.cust201_key = self.cust201_created["api_key"]
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _headers(self, key: str, bearer: bool = False) -> dict[str, str]:
        if bearer:
            return {"Authorization": f"Bearer {key}"}
        return {"X-API-Key": key}

    def _create_conversation(self, customer_id: str = "CUST-101", message: str = "where is my order 1002?") -> str:
        resp = self.client.post(
            "/api/v1/chat",
            headers=self._headers(self.admin_key),
            json={"customer_id": customer_id, "message": message},
        )
        self.assertEqual(resp.status_code, 200)
        return resp.json()["conversation_id"]

    def _create_handoff(self, customer_id: str = "CUST-301") -> tuple[str, str]:
        resp = self.client.post(
            "/api/v1/chat",
            headers=self._headers(self.admin_key),
            json={
                "customer_id": customer_id,
                "message": "Someone made an unauthorized IMPS transfer of ₹2,50,000 from my account, I am calling my lawyer!",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "escalated")
        return data["conversation_id"], data["handoff"]["handoff_id"]

    # --- SEC-01: Authentication & API Key Lifecycle ---
    def test_sec01_authentication_headers_and_401_envelopes(self) -> None:
        health = self.client.get("/api/v1/health")
        self.assertEqual(health.status_code, 200)

        for method, path, payload in (
            ("POST", "/api/v1/chat", {"customer_id": "CUST-101", "message": "hello"}),
            ("GET", "/api/v1/customers", None),
            ("GET", "/api/v1/analytics", None),
            ("GET", "/api/v1/keys", None),
            ("GET", "/api/v1/stream", None),
        ):
            res = (
                self.client.get(path)
                if method == "GET"
                else self.client.post(path, json=payload)
            )
            self.assertEqual(res.status_code, 401, f"Expected 401 for unauthenticated {method} {path}")
            body = res.json()
            self.assertEqual(body["error"]["code"], "UNAUTHORIZED")
            www_auth = res.headers.get("www-authenticate", "")
            self.assertIn("ApiKey", www_auth)
            self.assertIn("Bearer", www_auth)

        # Invalid/malformed keys rejected with 401
        for bad_headers in (
            {"X-API-Key": ""},
            {"X-API-Key": "rai_adm_invalid_token_123"},
            {"Authorization": "Bearer invalid-token"},
        ):
            bad_res = self.client.get("/api/v1/customers", headers=bad_headers)
            self.assertEqual(bad_res.status_code, 401)
            self.assertEqual(bad_res.json()["error"]["code"], "UNAUTHORIZED")

        # Both X-API-Key and Authorization: Bearer authenticate validly
        self.assertEqual(
            self.client.get("/api/v1/customers", headers=self._headers(self.agent_key)).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/customers",
                headers=self._headers(self.agent_key, bearer=True),
            ).status_code,
            200,
        )

    def test_sec01_api_keys_crud_revocation_and_reset_persistence(self) -> None:
        # Create customer, agent, and admin keys
        cust_resp = self.client.post(
            "/api/v1/keys",
            headers=self._headers(self.admin_key),
            json={"name": "portal-cust", "role": "customer", "customer_id": "CUST-102"},
        )
        self.assertEqual(cust_resp.status_code, 201)
        cust_data = cust_resp.json()
        self.assertTrue(cust_data["api_key"].startswith("rai_cus_"))
        self.assertEqual(cust_data["customer_id"], "CUST-102")

        agent_resp = self.client.post(
            "/api/v1/keys",
            headers=self._headers(self.admin_key),
            json={"name": "ops-agent", "role": "agent"},
        )
        self.assertEqual(agent_resp.status_code, 201)
        self.assertTrue(agent_resp.json()["api_key"].startswith("rai_age_"))

        # Validation: customer without customer_id or unknown customer_id
        self.assertEqual(
            self.client.post(
                "/api/v1/keys",
                headers=self._headers(self.admin_key),
                json={"name": "bad-cust", "role": "customer"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/keys",
                headers=self._headers(self.admin_key),
                json={"name": "missing-cust", "role": "customer", "customer_id": "CUST-999"},
            ).status_code,
            404,
        )

        # List keys without exposing hashes or plaintext keys
        list_resp = self.client.get("/api/v1/keys", headers=self._headers(self.admin_key))
        self.assertEqual(list_resp.status_code, 200)
        items = list_resp.json()["items"]
        self.assertGreaterEqual(len(items), 6)
        for item in items:
            self.assertNotIn("key_hash", item)
            self.assertNotIn("api_key", item)

        # Self-revocation is blocked (400 DOMAIN_VALIDATION_ERROR)
        self_revoke = self.client.delete(
            f"/api/v1/keys/{self.admin_created['key_id']}",
            headers=self._headers(self.admin_key),
        )
        self.assertEqual(self_revoke.status_code, 400)
        self.assertEqual(self_revoke.json()["error"]["code"], "DOMAIN_VALIDATION_ERROR")

        # Revoke created agent key -> subsequent call returns 401
        target_id = agent_resp.json()["key_id"]
        target_secret = agent_resp.json()["api_key"]
        revoke = self.client.delete(
            f"/api/v1/keys/{target_id}",
            headers=self._headers(self.admin_key),
        )
        self.assertEqual(revoke.status_code, 200)
        self.assertTrue(revoke.json()["revoked"])
        self.assertFalse(revoke.json()["key"]["is_active"])
        self.assertIsNotNone(revoke.json()["key"]["revoked_at"])
        self.assertEqual(
            self.client.get("/api/v1/customers", headers=self._headers(target_secret)).status_code,
            401,
        )

        # Demo reset MUST preserve customer-scoped api_keys
        reset_resp = self.client.post("/api/v1/demo/reset", headers=self._headers(self.admin_key))
        self.assertEqual(reset_resp.status_code, 200)
        still_works = self.client.get(
            "/api/v1/customers/CUST-102",
            headers=self._headers(cust_data["api_key"]),
        )
        self.assertEqual(still_works.status_code, 200)

    def test_sec01_ensure_bootstrap_keys_idempotent(self) -> None:
        iso_db = SupportDatabase(self.tmp_dir / "bootstrap_iso.db")
        first = iso_db.ensure_bootstrap_keys(
            pepper=SETTINGS.api_key_pepper,
            admin_key="rai_adm_fixed_bootstrap_admin_key_1",
            agent_key="rai_agt_fixed_bootstrap_agent_key_1",
            customer_key="rai_cus_fixed_bootstrap_cust_key_1",
            customer_id="CUST-101",
        )
        self.assertEqual(set(first.keys()), {"admin", "agent", "customer"})
        count_after_first = len(iso_db.list_api_keys())

        second = iso_db.ensure_bootstrap_keys(
            pepper=SETTINGS.api_key_pepper,
            admin_key="rai_adm_fixed_bootstrap_admin_key_1",
            agent_key="rai_agt_fixed_bootstrap_agent_key_1",
            customer_key="rai_cus_fixed_bootstrap_cust_key_1",
            customer_id="CUST-101",
        )
        self.assertEqual(second, {})
        self.assertEqual(len(iso_db.list_api_keys()), count_after_first)

    # --- SEC-02: Full 20-Route RBAC Matrix ---
    def test_sec02_full_20_route_rbac_matrix(self) -> None:
        cust101_conv = self._create_conversation("CUST-101", "wer my pakage order 1002 not came yet")
        survey_convs = {
            "customer": cust101_conv,
            "agent": self._create_conversation("CUST-101", "order 1002 update please"),
            "admin": self._create_conversation("CUST-101", "order 1002 tracking check"),
        }
        _, handoff_id = self._create_handoff("CUST-301")
        disposable_1 = self.db.create_api_key(
            name="disposable-1", role="agent", pepper=SETTINGS.api_key_pepper
        )["key_id"]
        disposable_2 = self.db.create_api_key(
            name="disposable-2", role="agent", pepper=SETTINGS.api_key_pepper
        )["key_id"]

        # Expected HTTP status codes for (customer, agent, admin) across all 20 routes
        route_cases: list[tuple[str, str, dict[str, Any] | None, tuple[int, int, int]]] = [
            ("GET", "/api/v1/health", None, (200, 200, 200)),
            ("POST", "/api/v1/chat", {"customer_id": "CUST-101", "message": "order status please"}, (200, 200, 200)),
            ("GET", "/api/v1/customers", None, (403, 200, 200)),
            ("GET", "/api/v1/customers/CUST-101", None, (200, 200, 200)),
            ("GET", f"/api/v1/conversations/{cust101_conv}", None, (200, 200, 200)),
            ("GET", "/api/v1/handoffs", None, (403, 200, 200)),
            ("POST", f"/api/v1/handoffs/{handoff_id}/claim", {"agent_name": "Agent Mia"}, (403, 200, 200)),
            (
                "POST",
                f"/api/v1/handoffs/{handoff_id}/reply",
                {"agent_name": "Agent Mia", "reply_text": "Investigating now.", "resolve_ticket": False},
                (403, 200, 200),
            ),
            ("GET", "/api/v1/proactive/alerts", None, (200, 200, 200)),
            ("POST", "/api/v1/proactive/scan", {}, (403, 200, 200)),
            (
                "POST",
                "/api/v1/surveys",
                {"conversation_id": cust101_conv, "csat_score": 5, "resolved_confirmed": True, "comment": "Great"},
                (200, 200, 200),
            ),
            ("POST", "/api/v1/model/retrain", {}, (403, 403, 202)),
            ("GET", "/api/v1/analytics", None, (403, 403, 200)),
            ("GET", "/api/v1/kb/docs", None, (403, 200, 200)),
            ("POST", "/api/v1/settings/threshold", {"confidence_threshold": 0.70}, (403, 403, 200)),
            ("POST", "/api/v1/keys", {"name": "matrix-key", "role": "agent"}, (403, 403, 201)),
            ("GET", "/api/v1/keys", None, (403, 403, 200)),
        ]

        role_keys = [
            ("customer", self.cust101_key),
            ("agent", self.agent_key),
            ("admin", self.admin_key),
        ]

        for method, path, payload, expected in route_cases:
            for idx, (role_name, key) in enumerate(role_keys):
                req_payload = (
                    {**payload, "conversation_id": survey_convs[role_name]}
                    if path == "/api/v1/surveys" and isinstance(payload, dict)
                    else payload
                )
                resp = (
                    self.client.get(path, headers=self._headers(key))
                    if method == "GET"
                    else self.client.post(path, headers=self._headers(key), json=req_payload)
                )
                self.assertEqual(
                    resp.status_code,
                    expected[idx],
                    f"RBAC mismatch for role={role_name} on {method} {path}: {resp.text}",
                )
                if expected[idx] == 403:
                    self.assertEqual(resp.json()["error"]["code"], "FORBIDDEN")

        # Route 18: GET /api/v1/stream (allowed for all 3 authenticated roles)
        for role_name, key in role_keys:
            with self.client.stream("GET", "/api/v1/stream", headers=self._headers(key)) as stream_resp:
                self.assertEqual(stream_resp.status_code, 200, f"Stream failed for {role_name}")
                first_line = next(stream_resp.iter_lines())
                decoded = first_line.decode("utf-8") if isinstance(first_line, bytes) else first_line
                self.assertIn("event: connected", decoded)
                self.app.state.event_bus.publish(
                    "chat_message", {"customer_id": "CUST-101", "status": "ok"}
                )

        # Route 19: DELETE /api/v1/keys/{key_id}
        self.assertEqual(
            self.client.delete(
                f"/api/v1/keys/{disposable_1}", headers=self._headers(self.cust101_key)
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/v1/keys/{disposable_1}", headers=self._headers(self.agent_key)
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/v1/keys/{disposable_2}", headers=self._headers(self.admin_key)
            ).status_code,
            200,
        )

        # Phase 4 routes: /api/v1/jobs* and /api/v1/webhooks*
        job_id = self.db.list_jobs()[0]["job_id"]
        created_webhook_id: str | None = None
        phase4_cases: list[tuple[str, str, dict[str, Any] | None, tuple[int, int, int]]] = [
            ("GET", "/api/v1/jobs", None, (403, 403, 200)),
            ("GET", f"/api/v1/jobs/{job_id}", None, (403, 403, 200)),
            (
                "POST",
                "/api/v1/webhooks",
                {
                    "url": "https://hooks.example.test/rbac",
                    "events": ["survey.submitted"],
                    "description": "RBAC check",
                },
                (403, 403, 201),
            ),
            ("GET", "/api/v1/webhooks", None, (403, 403, 200)),
        ]
        for method, path, payload, expected in phase4_cases:
            for idx, (role_name, key) in enumerate(role_keys):
                resp = (
                    self.client.get(path, headers=self._headers(key))
                    if method == "GET"
                    else self.client.post(path, headers=self._headers(key), json=payload)
                )
                self.assertEqual(
                    resp.status_code,
                    expected[idx],
                    f"Phase 4 RBAC mismatch for role={role_name} on {method} {path}: {resp.text}",
                )
                if expected[idx] == 403:
                    self.assertEqual(resp.json()["error"]["code"], "FORBIDDEN")
                elif method == "POST" and path == "/api/v1/webhooks" and role_name == "admin":
                    created_webhook_id = resp.json()["webhook_id"]

        assert created_webhook_id is not None
        for idx, (role_name, key) in enumerate(role_keys):
            deliv_resp = self.client.get(
                f"/api/v1/webhooks/{created_webhook_id}/deliveries",
                headers=self._headers(key),
            )
            expected_code = (403, 403, 200)[idx]
            self.assertEqual(
                deliv_resp.status_code,
                expected_code,
                f"Deliveries RBAC mismatch for role={role_name}: {deliv_resp.text}",
            )
            if expected_code == 403:
                self.assertEqual(deliv_resp.json()["error"]["code"], "FORBIDDEN")

        for role_name, key, expected_code in (
            ("customer", self.cust101_key, 403),
            ("agent", self.agent_key, 403),
            ("admin", self.admin_key, 200),
        ):
            del_resp = self.client.delete(
                f"/api/v1/webhooks/{created_webhook_id}",
                headers=self._headers(key),
            )
            self.assertEqual(
                del_resp.status_code,
                expected_code,
                f"Webhook delete RBAC mismatch for role={role_name}: {del_resp.text}",
            )
            if expected_code == 403:
                self.assertEqual(del_resp.json()["error"]["code"], "FORBIDDEN")

        # Route 20: POST /api/v1/demo/reset (tested last so seeded records remain intact above)
        self.assertEqual(
            self.client.post("/api/v1/demo/reset", headers=self._headers(self.cust101_key), json={}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/v1/demo/reset", headers=self._headers(self.agent_key), json={}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/v1/demo/reset", headers=self._headers(self.admin_key), json={}).status_code,
            200,
        )

    def test_sec02_phase3_crud_and_settings_rbac_matrix(self) -> None:
        role_keys = [
            ("customer", self.cust101_key),
            ("agent", self.agent_key),
            ("admin", self.admin_key),
        ]

        def _call(
            method: str, path: str, key: str, payload: dict[str, Any] | None = None
        ) -> Any:
            return self.client.request(
                method,
                path,
                headers=self._headers(key),
                json=payload,
            )

        # Cross-customer vs own GET /customers/{id}/records
        self.assertEqual(
            _call("GET", "/api/v1/customers/CUST-101/records", self.cust101_key).status_code,
            200,
        )
        cross_records = _call("GET", "/api/v1/customers/CUST-201/records", self.cust101_key)
        self.assertEqual(cross_records.status_code, 403)
        self.assertEqual(cross_records.json()["error"]["code"], "FORBIDDEN")

        new_customer = {
            "customer_id": "CUST-RBAC-99",
            "name": "Rohan Kapoor",
            "email": "rohan.kapoor@example.in",
            "industry": "ecommerce",
            "tier": "Standard",
            "preferred_language": "en",
            "lifetime_value": 12000.0,
        }
        new_record = {
            "record_id": "ORD-RBAC-1",
            "record_type": "order",
            "title": "Mechanical Keyboard",
            "amount": 4500.0,
            "status": "DELIVERED",
        }
        new_doc = {
            "doc_id": "DOC-RBAC-1",
            "industry": "ecommerce",
            "intent": "order_tracking_delay",
            "title": "RBAC Test Policy",
            "content": "Policy details for RBAC verification.",
        }
        new_workflow = {
            "intent": "rbac_test_intent",
            "workflow_id": "WF-RBAC-01",
            "autonomous_eligible": True,
            "risk_level": "low",
            "steps": ["Verify", "Respond"],
        }

        # (method, path, payload, (customer_code, agent_code, admin_code))
        cases: list[tuple[str, str, dict[str, Any] | None, tuple[int, int, int]]] = [
            ("POST", "/api/v1/customers", new_customer, (403, 403, 201)),
            ("PATCH", "/api/v1/customers/CUST-RBAC-99", {"tier": "Plus"}, (403, 403, 200)),
            ("POST", "/api/v1/customers/CUST-RBAC-99/records", new_record, (403, 403, 201)),
            (
                "PATCH",
                "/api/v1/customers/CUST-RBAC-99/records/ORD-RBAC-1",
                {"status": "RETURN_REQUESTED"},
                (403, 403, 200),
            ),
            ("DELETE", "/api/v1/customers/CUST-RBAC-99", None, (403, 403, 200)),
            ("POST", "/api/v1/kb/docs", new_doc, (403, 403, 201)),
            (
                "PUT",
                "/api/v1/kb/docs/DOC-RBAC-1",
                {
                    "industry": "ecommerce",
                    "intent": "order_tracking_delay",
                    "title": "RBAC Test Policy Updated",
                    "content": "Updated policy content.",
                },
                (403, 403, 200),
            ),
            ("DELETE", "/api/v1/kb/docs/DOC-RBAC-1", None, (403, 403, 200)),
            ("GET", "/api/v1/workflows", None, (403, 200, 200)),
            ("GET", "/api/v1/workflows/order_tracking_delay", None, (403, 200, 200)),
            ("POST", "/api/v1/workflows", new_workflow, (403, 403, 201)),
            (
                "PUT",
                "/api/v1/workflows/rbac_test_intent",
                {
                    "workflow_id": "WF-RBAC-01",
                    "autonomous_eligible": False,
                    "risk_level": "medium",
                    "steps": ["Escalate"],
                },
                (403, 403, 200),
            ),
            ("DELETE", "/api/v1/workflows/rbac_test_intent", None, (403, 403, 200)),
            ("GET", "/api/v1/settings", None, (403, 403, 200)),
            ("PATCH", "/api/v1/settings", {"confidence_threshold": 0.68}, (403, 403, 200)),
        ]

        for method, path, payload, expected in cases:
            for idx, (role_name, key) in enumerate(role_keys):
                resp = _call(method, path, key, payload)
                self.assertEqual(
                    resp.status_code,
                    expected[idx],
                    f"Phase 3 RBAC mismatch for role={role_name} on {method} {path}: {resp.text}",
                )
                if expected[idx] == 403:
                    self.assertEqual(resp.json()["error"]["code"], "FORBIDDEN")

    # --- SEC-03: Cross-Customer IDOR & Stream Filtering ---
    def test_sec03_cross_customer_idor_protection(self) -> None:
        cust101_conv = self._create_conversation("CUST-101", "where is order 1002?")
        cust201_conv = self._create_conversation("CUST-201", "network down no signal")

        # Generate proactive alerts for multiple customers (CUST-102, CUST-103, CUST-201, etc.)
        scan_resp = self.client.post("/api/v1/proactive/scan", headers=self._headers(self.agent_key), json={})
        self.assertEqual(scan_resp.status_code, 200)
        # Also create an explicit CUST-101 proactive alert so CUST-101 has its own alert
        self.db.create_proactive_alert(
            customer_id="CUST-101",
            record_id="ORD-1002",
            issue_type="delayed_delivery",
            severity="medium",
            language="en",
            outreach_message="Your order ORD-1002 is delayed.",
            conversation_id=cust101_conv,
        )

        cust101_hdrs = self._headers(self.cust101_key)

        # Customer CUST-101 targeting CUST-201 or nonexistent customer receives 403 FORBIDDEN
        for method, path, payload in (
            ("POST", "/api/v1/chat", {"customer_id": "CUST-201", "message": "peek"}),
            ("GET", "/api/v1/customers/CUST-201", None),
            ("GET", "/api/v1/customers/CUST-NONEXISTENT", None),
            ("GET", f"/api/v1/conversations/{cust201_conv}", None),
            (
                "POST",
                "/api/v1/surveys",
                {"conversation_id": cust201_conv, "csat_score": 1, "resolved_confirmed": False},
            ),
            ("GET", "/api/v1/proactive/alerts?customer_id=CUST-201", None),
        ):
            res = (
                self.client.get(path, headers=cust101_hdrs)
                if method == "GET"
                else self.client.post(path, headers=cust101_hdrs, json=payload)
            )
            self.assertEqual(res.status_code, 403, f"IDOR check failed on {method} {path}: {res.text}")
            self.assertEqual(res.json()["error"]["code"], "FORBIDDEN")

        # GET /api/v1/proactive/alerts without query param scopes to CUST-101 only
        alerts_res = self.client.get("/api/v1/proactive/alerts", headers=cust101_hdrs)
        self.assertEqual(alerts_res.status_code, 200)
        alert_items = alerts_res.json()["items"]
        self.assertGreaterEqual(len(alert_items), 1)
        self.assertTrue(all(a["customer_id"] == "CUST-101" for a in alert_items))

        # Passing CUST-101's conversation_id with customer_id="CUST-201" (even as admin/agent) -> 403
        for key in (self.agent_key, self.admin_key):
            cross_chat = self.client.post(
                "/api/v1/chat",
                headers=self._headers(key),
                json={
                    "customer_id": "CUST-201",
                    "conversation_id": cust101_conv,
                    "message": "cross tenant hijack attempt",
                },
            )
            self.assertEqual(cross_chat.status_code, 403)
            self.assertEqual(cross_chat.json()["error"]["code"], "FORBIDDEN")

        # Unknown conversation_id returns 404 ENTITY_NOT_FOUND without silently creating a new row
        before_count = len(self.db.list_conversations("CUST-101"))
        unknown_conv = self.client.post(
            "/api/v1/chat",
            headers=self._headers(self.admin_key),
            json={
                "customer_id": "CUST-101",
                "conversation_id": "CONV-NOPE",
                "message": "should not create conversation",
            },
        )
        self.assertEqual(unknown_conv.status_code, 404)
        self.assertEqual(unknown_conv.json()["error"]["code"], "ENTITY_NOT_FOUND")
        self.assertEqual(len(self.db.list_conversations("CUST-101")), before_count)

    def test_sec03_event_bus_and_sse_stream_customer_isolation(self) -> None:
        # Direct EventBus.stream(customer_id="CUST-101") unit check
        bus = EventBus()
        gen = bus.stream(heartbeat_seconds=0.5, customer_id="CUST-101")
        connected_frame = next(gen)
        self.assertIn("event: connected", connected_frame)

        bus.publish("chat_message", {"customer_id": "CUST-201", "conversation_id": "CONV-201"})
        bus.publish("threshold_updated", {"confidence_threshold": 0.72})
        bus.publish("demo_reset", {"status": "reset"})
        bus.publish("chat_message", {"customer_id": "CUST-101", "conversation_id": "CONV-101"})

        delivered = next(gen)
        self.assertIn("CONV-101", delivered)
        self.assertNotIn("CONV-201", delivered)
        self.assertNotIn("threshold_updated", delivered)
        self.assertNotIn("demo_reset", delivered)
        gen.close()

        # HTTP GET /api/v1/stream integration check under customer key
        with self.client.stream(
            "GET", "/api/v1/stream", headers=self._headers(self.cust101_key)
        ) as stream_resp:
            self.assertEqual(stream_resp.status_code, 200)
            lines_iter = stream_resp.iter_lines()
            conn_event = next(lines_iter)
            conn_data = next(lines_iter)
            # Consume blank SSE frame separator if yielded
            conn_str = conn_event.decode("utf-8") if isinstance(conn_event, bytes) else conn_event
            self.assertIn("event: connected", conn_str)
            self.assertTrue(conn_data is not None)

            self.app.state.event_bus.publish(
                "chat_message", {"customer_id": "CUST-201", "conversation_id": "CONV-SECRET-201"}
            )
            self.app.state.event_bus.publish(
                "threshold_updated", {"confidence_threshold": 0.88}
            )
            self.app.state.event_bus.publish(
                "proactive_alert", {"customer_id": "CUST-101", "count": 1}
            )

            collected: list[str] = []
            for raw_line in lines_iter:
                text_line = raw_line.decode("utf-8") if isinstance(raw_line, bytes) else raw_line
                if text_line:
                    collected.append(text_line)
                if any('"CUST-101"' in item for item in collected):
                    break
            joined = "\n".join(collected)
            self.assertIn("event: proactive_alert", joined)
            self.assertIn('"CUST-101"', joined)
            self.assertNotIn("CONV-SECRET-201", joined)
            self.assertNotIn("threshold_updated", joined)
            self.app.state.event_bus.publish(
                "chat_message", {"customer_id": "CUST-101", "status": "close"}
            )

    # --- SEC-04: Consistent PII Masking Across All 4 Paths ---
    def test_sec04_pii_masking_across_scorer_workflows_handoff_and_surveys(self) -> None:
        raw_msg = (
            "wer my pakage ORD-1002 amt ₹2,50,000 card 4532-8910-2234-4821 "
            "pan ABCDE1234F aadhaar 1234-5678-9012 otp 982145"
        )
        captured: dict[str, list[str]] = {"scorer": [], "workflow": []}

        orig_score = self.app.state.orchestrator.scorer.score
        orig_execute = self.app.state.orchestrator.workflows.execute

        def spy_score(**kwargs: Any) -> Any:
            captured["scorer"].append(kwargs["user_text"])
            return orig_score(**kwargs)

        def spy_execute(**kwargs: Any) -> Any:
            captured["workflow"].append(kwargs["user_text"])
            return orig_execute(**kwargs)

        # Lower threshold temporarily so workflow branch runs even with high ₹ amount
        self.app.state.orchestrator.scorer.threshold = 0.10
        self.app.state.orchestrator.scorer.score = spy_score
        self.app.state.orchestrator.workflows.execute = spy_execute
        try:
            chat_resp = self.client.post(
                "/api/v1/chat",
                headers=self._headers(self.cust101_key),
                json={"customer_id": "CUST-101", "message": raw_msg},
            )
            self.assertEqual(chat_resp.status_code, 200)
            conv_id = chat_resp.json()["conversation_id"]
        finally:
            self.app.state.orchestrator.scorer.score = orig_score
            self.app.state.orchestrator.workflows.execute = orig_execute
            self.app.state.orchestrator.scorer.threshold = 0.65

        self.assertEqual(len(captured["scorer"]), 1)
        self.assertEqual(len(captured["workflow"]), 1)
        for path_name in ("scorer", "workflow"):
            seen_text = captured[path_name][0]
            self.assertIn("[PAN-REDACTED]", seen_text)
            self.assertIn("[AADHAAR-REDACTED]", seen_text)
            self.assertIn("XXXX-XXXX-XXXX-4821", seen_text)
            self.assertIn("[OTP-REDACTED]", seen_text)
            self.assertIn("ORD-1002", seen_text)
            self.assertIn("₹2,50,000", seen_text)
            self.assertNotIn("ABCDE1234F", seen_text)
            self.assertNotIn("1234-5678-9012", seen_text)
            self.assertNotIn("4532-8910-2234-4821", seen_text)
            self.assertNotIn("982145", seen_text)

        # Gap 3: HandoffService.send_agent_reply masks reply_text & resolution_notes
        _, handoff_id = self._create_handoff("CUST-301")
        reply_resp = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/reply",
            headers=self._headers(self.agent_key),
            json={
                "agent_name": "Agent Mia",
                "reply_text": "Verified card 4532-8910-2234-4821 and PAN ABCDE1234F for ORD-1002 ₹2,50,000.",
                "resolve_ticket": True,
                "resolution_notes": "Aadhaar 1234-5678-9012 matched; refund ₹2,50,000 approved.",
            },
        )
        self.assertEqual(reply_resp.status_code, 200)
        persisted_ho = self.db.get_handoff(handoff_id)
        assert persisted_ho is not None
        self.assertIn("[AADHAAR-REDACTED]", persisted_ho["resolution_notes"])
        self.assertIn("₹2,50,000", persisted_ho["resolution_notes"])
        self.assertNotIn("1234-5678-9012", persisted_ho["resolution_notes"])

        agent_msgs = [
            m for m in persisted_ho["transcript"] if m["sender"] == "human_agent"
        ]
        self.assertEqual(len(agent_msgs), 1)
        self.assertIn("XXXX-XXXX-XXXX-4821", agent_msgs[0]["text"])
        self.assertIn("[PAN-REDACTED]", agent_msgs[0]["text"])
        self.assertIn("ORD-1002", agent_msgs[0]["text"])
        self.assertNotIn("ABCDE1234F", agent_msgs[0]["text"])
        self.assertNotIn("4532-8910-2234-4821", agent_msgs[0]["text"])

        # Gap 4: SurveyFeedbackService.submit_survey masks comment & feedback_records.user_text
        # Also inject raw PII into a legacy message to verify defensive feedback masking
        conv_with_raw = self.db.create_conversation(
            customer_id="CUST-101", industry="ecommerce", detected_language="en"
        )
        self.db.add_message(
            conversation_id=conv_with_raw["conversation_id"],
            sender="customer",
            text="Legacy unmasked PAN ABCDE1234F for ORD-1002",
            language="en",
            intent="order_tracking_delay",
        )
        survey_resp = self.client.post(
            "/api/v1/surveys",
            headers=self._headers(self.cust101_key),
            json={
                "conversation_id": conv_with_raw["conversation_id"],
                "csat_score": 5,
                "resolved_confirmed": True,
                "comment": "My PAN ABCDE1234F and Aadhaar 1234-5678-9012 worked for ORD-1002 ₹2,50,000",
            },
        )
        self.assertEqual(survey_resp.status_code, 200)
        srv_data = survey_resp.json()
        self.assertIn("[PAN-REDACTED]", srv_data["survey"]["comment"])
        self.assertIn("[AADHAAR-REDACTED]", srv_data["survey"]["comment"])
        self.assertIn("ORD-1002", srv_data["survey"]["comment"])
        self.assertIn("₹2,50,000", srv_data["survey"]["comment"])
        self.assertNotIn("ABCDE1234F", srv_data["survey"]["comment"])
        self.assertNotIn("1234-5678-9012", srv_data["survey"]["comment"])

        fb = srv_data["feedback_recorded"]
        self.assertIsNotNone(fb)
        self.assertIn("[PAN-REDACTED]", fb["user_text"])
        self.assertIn("ORD-1002", fb["user_text"])
        self.assertNotIn("ABCDE1234F", fb["user_text"])

    # --- SEC-05: Rate Limiting & Demo Reset Gating ---
    def test_sec05_rate_limiting_and_demo_endpoint_gating(self) -> None:
        rl_app = create_app(
            db_path=str(self.tmp_dir / "rl_test.db"),
            model_path=str(self.model_path),
            enable_demo_endpoints=False,
            rate_limit_overrides={"default": 2, "chat": 2, "retrain": 1},
        )
        rl_admin = rl_app.state.db.create_api_key(
            name="rl-admin", role="admin", pepper=SETTINGS.api_key_pepper
        )["api_key"]
        rl_cust = rl_app.state.db.create_api_key(
            name="rl-cust",
            role="customer",
            customer_id="CUST-101",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]

        with TestClient(rl_app) as rl_client:
            # enable_demo_endpoints=False blocks POST /api/v1/demo/reset even for admin
            demo_blocked = rl_client.post(
                "/api/v1/demo/reset",
                headers=self._headers(rl_admin),
                json={},
            )
            self.assertEqual(demo_blocked.status_code, 403)
            self.assertEqual(demo_blocked.json()["error"]["code"], "FORBIDDEN")

            # Per-key chat rate limit (budget=2)
            for _ in range(2):
                ok_chat = rl_client.post(
                    "/api/v1/chat",
                    headers=self._headers(rl_cust),
                    json={"customer_id": "CUST-101", "message": "where is order 1002"},
                )
                self.assertEqual(ok_chat.status_code, 200)
            limited_chat = rl_client.post(
                "/api/v1/chat",
                headers=self._headers(rl_cust),
                json={"customer_id": "CUST-101", "message": "third request"},
            )
            self.assertEqual(limited_chat.status_code, 429)
            self.assertEqual(limited_chat.json()["error"]["code"], "TOO_MANY_REQUESTS")
            self.assertGreaterEqual(int(limited_chat.headers.get("retry-after", "0")), 1)

            # Separate key has its own independent chat budget
            other_key_chat = rl_client.post(
                "/api/v1/chat",
                headers=self._headers(rl_admin),
                json={"customer_id": "CUST-101", "message": "admin key not throttled"},
            )
            self.assertEqual(other_key_chat.status_code, 200)

            # Retrain rate limit (budget=1)
            retrain_1 = rl_client.post(
                "/api/v1/model/retrain",
                headers=self._headers(rl_admin),
                json={},
            )
            self.assertEqual(retrain_1.status_code, 202)
            retrain_2 = rl_client.post(
                "/api/v1/model/retrain",
                headers=self._headers(rl_admin),
                json={},
            )
            self.assertEqual(retrain_2.status_code, 429)
            self.assertEqual(retrain_2.json()["error"]["code"], "TOO_MANY_REQUESTS")
            self.assertGreaterEqual(int(retrain_2.headers.get("retry-after", "0")), 1)

            # IP-based rate limit on public /api/v1/health (default=2)
            self.assertEqual(rl_client.get("/api/v1/health").status_code, 200)
            self.assertEqual(rl_client.get("/api/v1/health").status_code, 200)
            limited_health = rl_client.get("/api/v1/health")
            self.assertEqual(limited_health.status_code, 429)
            self.assertEqual(limited_health.json()["error"]["code"], "TOO_MANY_REQUESTS")
            self.assertGreaterEqual(int(limited_health.headers.get("retry-after", "0")), 1)

        # Enabled demo endpoint succeeds for admin (verified on main self.app)
        demo_ok = self.client.post(
            "/api/v1/demo/reset",
            headers=self._headers(self.admin_key),
            json={},
        )
        self.assertEqual(demo_ok.status_code, 200)

    # --- SEC-06: Static XSS & Delegated Handler Verification ---
    def test_sec06_static_xss_remediation_and_delegated_listeners(self) -> None:
        js = (ROOT_DIR / "static" / "app.js").read_text(encoding="utf-8")
        html = (ROOT_DIR / "templates" / "index.html").read_text(encoding="utf-8")
        inline_handler_re = re.compile(r"(?<![.\w])on[a-z]+\s*=", re.I)

        self.assertIsNone(
            inline_handler_re.search(js),
            f"Unexpected inline DOM event handler(s) in static/app.js: {inline_handler_re.findall(js)}",
        )
        self.assertIsNone(
            inline_handler_re.search(html),
            f"Unexpected inline DOM event handler(s) in templates/index.html: {inline_handler_re.findall(html)}",
        )
        self.assertIn("&quot;", js)
        self.assertIn("&#39;", js)
        self.assertIn('data-action="open-conversation"', js)
        self.assertIn('data-action="select-handoff"', js)
        self.assertIn("addEventListener", js)
        self.assertIn("proactiveBanner", js)
        self.assertIn("customerConversationsList", js)
        self.assertIn("proactiveAlertsList", js)
        self.assertIn("handoffList", js)
        self.assertIn("/api/v1/", js)
        self.assertIsNone(
            re.search(r'["\'\x60]/api/(?!v1/)', js),
            "Unexpected legacy unversioned /api/ URL in static/app.js",
        )
        self.assertNotIn("new EventSource", js)
        self.assertIn("X-API-Key", js)
        self.assertIn("getReader", js)
        self.assertIn("/api/v1/jobs/", js)
        self.assertIn("data.items", js)
        self.assertIn("data?.error?.message", js)
        self.assertIsNone(re.search(r"rai_(?:adm|agt|cst)_", js))
        self.assertIsNone(re.search(r"rai_(?:adm|agt|cst)_", html))


if __name__ == "__main__":
    unittest.main()
