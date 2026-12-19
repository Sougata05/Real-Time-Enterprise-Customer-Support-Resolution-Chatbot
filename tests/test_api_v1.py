"""API contract tests for FastAPI /api/v1 endpoints, OpenAPI, middleware, and error envelopes."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from api.app import create_app
from api.errors import DomainValidationError
from config import SETTINGS


class FastAPIV1ContractTests(unittest.TestCase):
    """Contract tests covering API-01 through API-05 behaviors."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="api_v1_test_"))
        self.db_path = self.tmp_dir / "test_support.db"
        self.model_path = self.tmp_dir / "intent_pipeline.joblib"
        self.app = create_app(
            db_path=str(self.db_path),
            confidence_threshold=0.65,
            model_path=str(self.model_path),
            enable_demo_endpoints=True,
        )
        self.admin_key = self.app.state.db.create_api_key(
            name="test-contract-admin",
            role="admin",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]
        self.client = TestClient(self.app)
        self.client.headers.update({"X-API-Key": self.admin_key})

    def tearDown(self) -> None:
        self.client.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_openapi_and_docs_available(self) -> None:
        spec_resp = self.client.get("/openapi.json")
        self.assertEqual(spec_resp.status_code, 200)
        spec = spec_resp.json()
        self.assertTrue(spec["openapi"].startswith("3.1."))

        paths = spec["paths"]
        self.assertNotIn("/", paths)
        expected_paths = [
            "/api/v1/health",
            "/api/v1/chat",
            "/api/v1/customers",
            "/api/v1/customers/{customer_id}",
            "/api/v1/customers/{customer_id}/records",
            "/api/v1/customers/{customer_id}/records/{record_id}",
            "/api/v1/conversations/{conversation_id}",
            "/api/v1/handoffs",
            "/api/v1/handoffs/{handoff_id}/claim",
            "/api/v1/handoffs/{handoff_id}/reply",
            "/api/v1/proactive/alerts",
            "/api/v1/proactive/scan",
            "/api/v1/surveys",
            "/api/v1/model/retrain",
            "/api/v1/jobs",
            "/api/v1/jobs/{job_id}",
            "/api/v1/webhooks",
            "/api/v1/webhooks/{webhook_id}",
            "/api/v1/webhooks/{webhook_id}/deliveries",
            "/api/v1/analytics",
            "/api/v1/kb/docs",
            "/api/v1/kb/docs/{doc_id}",
            "/api/v1/workflows",
            "/api/v1/workflows/{intent}",
            "/api/v1/settings",
            "/api/v1/settings/threshold",
            "/api/v1/demo/reset",
            "/api/v1/stream",
            "/api/v1/keys",
            "/api/v1/keys/{key_id}",
        ]
        for path in expected_paths:
            self.assertIn(path, paths)

        for conflict_path, conflict_method in (
            ("/api/v1/customers", "post"),
            ("/api/v1/surveys", "post"),
            ("/api/v1/handoffs/{handoff_id}/claim", "post"),
        ):
            responses = paths[conflict_path][conflict_method]["responses"]
            self.assertIn("409", responses)
            self.assertIn("ErrorEnvelope", json.dumps(responses["409"]))

        schemas = spec["components"]["schemas"]
        self.assertIn("ChatResponse", schemas)
        self.assertIn("ErrorEnvelope", schemas)
        self.assertTrue(any(name.startswith("PaginatedResponse") for name in schemas))

        security_schemes = spec["components"]["securitySchemes"]
        self.assertIn("ApiKeyAuth", security_schemes)
        self.assertIn("BearerAuth", security_schemes)

        docs_resp = self.client.get("/docs")
        self.assertEqual(docs_resp.status_code, 200)
        self.assertIn("text/html", docs_resp.headers.get("content-type", ""))

        redoc_resp = self.client.get("/redoc")
        self.assertEqual(redoc_resp.status_code, 200)
        self.assertIn("text/html", redoc_resp.headers.get("content-type", ""))

    def test_error_envelopes_404_422_400_500(self) -> None:
        # 404 on unknown route
        unknown = self.client.get("/api/v1/unknown")
        self.assertEqual(unknown.status_code, 404)
        unknown_body = unknown.json()
        self.assertEqual(unknown_body["error"]["code"], "NOT_FOUND")
        self.assertEqual(unknown_body["error"]["request_id"], unknown.headers["x-request-id"])
        self.assertIn("details", unknown_body["error"])

        # 404 on missing domain entities
        for route in (
            ("GET", "/api/v1/customers/CUST-MISSING", None),
            ("GET", "/api/v1/conversations/CONV-MISSING", None),
            ("POST", "/api/v1/handoffs/HO-MISSING/claim", {"agent_name": "Agent Mia"}),
        ):
            method, path, payload = route
            resp = (
                self.client.get(path)
                if method == "GET"
                else self.client.post(path, json=payload)
            )
            self.assertEqual(resp.status_code, 404)
            body = resp.json()
            self.assertEqual(body["error"]["code"], "ENTITY_NOT_FOUND")
            self.assertTrue(body["error"]["message"])
            self.assertIn("details", body["error"])
            self.assertEqual(body["error"]["request_id"], resp.headers["x-request-id"])

        # 422 on validation errors
        bad_chat = self.client.post(
            "/api/v1/chat",
            json={"customer_id": "CUST-101", "message": "   "},
        )
        bad_limit_zero = self.client.get("/api/v1/customers?limit=0")
        bad_limit_high = self.client.get("/api/v1/customers?limit=500")
        bad_survey = self.client.post(
            "/api/v1/surveys",
            json={
                "conversation_id": "CONV-1",
                "csat_score": "not-an-int",
                "resolved_confirmed": True,
            },
        )
        for resp in (bad_chat, bad_limit_zero, bad_limit_high, bad_survey):
            self.assertEqual(resp.status_code, 422)
            body = resp.json()
            self.assertEqual(body["error"]["code"], "REQUEST_VALIDATION_ERROR")
            self.assertIsInstance(body["error"]["details"], list)
            self.assertEqual(body["error"]["request_id"], resp.headers["x-request-id"])
            json.dumps(body)

        # 400 DomainValidationError and 500 unhandled RuntimeError on isolated test app
        err_app = create_app(
            db_path=str(self.tmp_dir / "err_test.db"),
            model_path=str(self.model_path),
        )

        @err_app.get("/_test/domain-error")
        def _raise_domain_error() -> None:
            raise DomainValidationError("Invalid domain state", details={"field": "status"})

        @err_app.get("/_test/unhandled-error")
        def _raise_unhandled_error() -> None:
            raise RuntimeError("sensitive internal trace details")

        with TestClient(err_app, raise_server_exceptions=False) as err_client:
            dom_resp = err_client.get("/_test/domain-error")
            self.assertEqual(dom_resp.status_code, 400)
            dom_body = dom_resp.json()
            self.assertEqual(dom_body["error"]["code"], "DOMAIN_VALIDATION_ERROR")
            self.assertEqual(dom_body["error"]["message"], "Invalid domain state")
            self.assertEqual(dom_body["error"]["details"], {"field": "status"})
            self.assertEqual(dom_body["error"]["request_id"], dom_resp.headers["x-request-id"])

            srv_resp = err_client.get("/_test/unhandled-error")
            self.assertEqual(srv_resp.status_code, 500)
            srv_body = srv_resp.json()
            self.assertEqual(srv_body["error"]["code"], "INTERNAL_SERVER_ERROR")
            self.assertIsNone(srv_body["error"]["details"])
            self.assertEqual(srv_body["error"]["request_id"], srv_resp.headers["x-request-id"])
            self.assertNotIn("sensitive internal trace details", srv_resp.text)
            self.assertNotIn("Traceback", srv_resp.text)

    def test_request_id_echo_and_generation(self) -> None:
        ok_resp = self.client.get(
            "/api/v1/health",
            headers={"X-Request-ID": "custom-req-42"},
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.headers["x-request-id"], "custom-req-42")

        err_resp = self.client.get(
            "/api/v1/unknown",
            headers={"X-Request-ID": "custom-req-42"},
        )
        self.assertEqual(err_resp.status_code, 404)
        self.assertEqual(err_resp.headers["x-request-id"], "custom-req-42")
        self.assertEqual(err_resp.json()["error"]["request_id"], "custom-req-42")

        gen_resp = self.client.get("/api/v1/health")
        gen_rid = gen_resp.headers["x-request-id"]
        self.assertEqual(len(gen_rid), 32)
        int(gen_rid, 16)

        too_long = "a" * 129
        long_resp = self.client.get("/api/v1/health", headers={"X-Request-ID": too_long})
        long_rid = long_resp.headers["x-request-id"]
        self.assertNotEqual(long_rid, too_long)
        self.assertEqual(len(long_rid), 32)
        int(long_rid, 16)

    def test_cors_preflight_and_expose_headers(self) -> None:
        preflight = self.client.options(
            "/api/v1/health",
            headers={
                "Origin": "http://localhost:5050",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(
            preflight.headers.get("access-control-allow-origin"),
            "http://localhost:5050",
        )

        get_resp = self.client.get(
            "/api/v1/health",
            headers={"Origin": "http://localhost:5050"},
        )
        self.assertEqual(get_resp.status_code, 200)
        self.assertEqual(
            get_resp.headers.get("access-control-allow-origin"),
            "http://localhost:5050",
        )
        self.assertIn(
            "x-request-id",
            get_resp.headers.get("access-control-expose-headers", "").lower(),
        )

    def test_payload_limit_413_envelope(self) -> None:
        oversized = b"{}" + b" " * (SETTINGS.max_request_bytes + 100)
        resp = self.client.post(
            "/api/v1/chat",
            content=oversized,
            headers={
                "Content-Type": "application/json",
                "X-Request-ID": "payload-too-large-1",
            },
        )
        self.assertEqual(resp.status_code, 413)
        self.assertEqual(resp.headers["x-request-id"], "payload-too-large-1")
        body = resp.json()
        self.assertEqual(body["error"]["code"], "PAYLOAD_TOO_LARGE")
        self.assertEqual(body["error"]["details"], {"max_bytes": SETTINGS.max_request_bytes})
        self.assertEqual(body["error"]["request_id"], "payload-too-large-1")

    def test_pagination_metadata_across_collections(self) -> None:
        # Seed a handoff and proactive alerts
        esc = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "Someone made an unauthorized IMPS transfer of ₹2,50,000 from my account, I am calling my lawyer!",
            },
        )
        self.assertEqual(esc.status_code, 200)
        scan = self.client.post("/api/v1/proactive/scan", json={})
        self.assertEqual(scan.status_code, 200)

        cust_page = self.client.get("/api/v1/customers?limit=2&offset=1").json()
        self.assertEqual(len(cust_page["items"]), 2)
        self.assertGreaterEqual(cust_page["total"], 5)
        self.assertEqual(cust_page["limit"], 2)
        self.assertEqual(cust_page["offset"], 1)

        ho_page = self.client.get("/api/v1/handoffs?limit=1&offset=0").json()
        self.assertEqual(len(ho_page["items"]), 1)
        self.assertEqual(ho_page["total"], 1)
        self.assertEqual(ho_page["limit"], 1)
        self.assertEqual(ho_page["offset"], 0)

        alert_page = self.client.get("/api/v1/proactive/alerts?limit=2&offset=0").json()
        self.assertEqual(len(alert_page["items"]), 2)
        self.assertGreaterEqual(alert_page["total"], 3)
        self.assertEqual(alert_page["limit"], 2)
        self.assertEqual(alert_page["offset"], 0)

        kb_page = self.client.get("/api/v1/kb/docs?limit=3&offset=1").json()
        self.assertEqual(len(kb_page["items"]), 3)
        self.assertGreater(kb_page["total"], 3)
        self.assertEqual(kb_page["limit"], 3)
        self.assertEqual(kb_page["offset"], 1)

    def test_web_ui_toggle_and_sse_stream(self) -> None:
        root_resp = self.client.get("/")
        self.assertEqual(root_resp.status_code, 200)
        self.assertIn("text/html", root_resp.headers.get("content-type", ""))

        static_resp = self.client.get("/static/app.js")
        self.assertEqual(static_resp.status_code, 200)

        headless_app = create_app(
            db_path=str(self.tmp_dir / "headless.db"),
            model_path=str(self.model_path),
            serve_web_ui=False,
        )
        self.assertFalse(headless_app.state.serve_web_ui)
        with TestClient(headless_app) as headless_client:
            ui_off = headless_client.get("/")
            self.assertEqual(ui_off.status_code, 404)
            self.assertEqual(ui_off.json()["error"]["code"], "NOT_FOUND")
            static_off = headless_client.get("/static/app.js")
            self.assertEqual(static_off.status_code, 404)
            self.assertEqual(static_off.json()["error"]["code"], "NOT_FOUND")
            self.assertEqual(headless_client.get("/api/v1/health").status_code, 200)
            self.assertEqual(headless_client.get("/docs").status_code, 200)

        with self.client.stream("GET", "/api/v1/stream") as stream_resp:
            self.assertEqual(stream_resp.status_code, 200)
            self.assertIn("text/event-stream", stream_resp.headers.get("content-type", ""))
            lines: list[str] = []
            for raw_line in stream_resp.iter_lines():
                line = raw_line.decode("utf-8") if isinstance(raw_line, bytes) else raw_line
                if line:
                    lines.append(line)
                if len(lines) >= 2:
                    break
            self.assertIn("event: connected", lines[0])
            self.assertIn('"status": "live"', lines[1])

    def test_already_escalated_chat_turn_response_schema(self) -> None:
        first_turn = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "Someone made an unauthorized IMPS transfer of ₹2,50,000 from my account, I am calling my lawyer!",
            },
        ).json()
        self.assertEqual(first_turn["status"], "escalated")
        conv_id = first_turn["conversation_id"]

        second_turn = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "conversation_id": conv_id,
                "message": "Any update on my case?",
            },
        )
        self.assertEqual(second_turn.status_code, 200)
        body = second_turn.json()
        self.assertEqual(body["status"], "escalated")
        self.assertEqual(body["rag_docs"], [])
        self.assertIsNone(body["workflow_result"])
        self.assertEqual(body["confidence"]["breakdown"], {})
        self.assertIsNotNone(body["handoff"])

    def test_collection_query_filters(self) -> None:
        # 1. Handoff ?status= filter across pending -> claimed -> resolved
        esc = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "Someone made an unauthorized IMPS transfer of ₹2,50,000 from my account, I am calling my lawyer!",
            },
        )
        self.assertEqual(esc.status_code, 200)
        handoff_id = esc.json()["handoff"]["handoff_id"]

        claim_resp = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/claim",
            json={"agent_name": "Agent Filter"},
        )
        self.assertEqual(claim_resp.status_code, 200)

        claimed_list = self.client.get("/api/v1/handoffs?status=claimed").json()
        pending_list = self.client.get("/api/v1/handoffs?status=pending").json()
        self.assertIn(handoff_id, [h["handoff_id"] for h in claimed_list["items"]])
        self.assertNotIn(handoff_id, [h["handoff_id"] for h in pending_list["items"]])

        resolve_resp = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/reply",
            json={
                "agent_name": "Agent Filter",
                "reply_text": "Locked outbound transfers and logged RBI compliance case.",
                "resolve_ticket": True,
            },
        )
        self.assertEqual(resolve_resp.status_code, 200)

        resolved_list = self.client.get("/api/v1/handoffs?status=resolved").json()
        self.assertIn(handoff_id, [h["handoff_id"] for h in resolved_list["items"]])

        # 2. Proactive alerts ?customer_id= filter
        scan_resp = self.client.post("/api/v1/proactive/scan", json={})
        self.assertEqual(scan_resp.status_code, 200)
        cust_alerts = self.client.get("/api/v1/proactive/alerts?customer_id=CUST-102").json()
        self.assertGreaterEqual(cust_alerts["total"], 1)
        self.assertTrue(
            all(alert["customer_id"] == "CUST-102" for alert in cust_alerts["items"])
        )

        # 3. KB docs ?industry= filter
        telecom_docs = self.client.get("/api/v1/kb/docs?industry=telecom").json()
        self.assertGreaterEqual(telecom_docs["total"], 1)
        self.assertTrue(
            all(doc["industry"] == "telecom" for doc in telecom_docs["items"])
        )

        # 4. Jobs ?status= filter
        retrain_resp = self.client.post("/api/v1/model/retrain", json={})
        self.assertEqual(retrain_resp.status_code, 202)
        job_id = retrain_resp.json()["job_id"]
        job_status = ""
        for _ in range(40):
            job_resp = self.client.get(f"/api/v1/jobs/{job_id}")
            self.assertEqual(job_resp.status_code, 200)
            job_status = job_resp.json()["status"]
            if job_status in ("succeeded", "failed"):
                break
        self.assertEqual(job_status, "succeeded")

        succeeded_jobs = self.client.get("/api/v1/jobs?status=succeeded").json()
        queued_jobs = self.client.get("/api/v1/jobs?status=queued").json()
        self.assertIn(job_id, [j["job_id"] for j in succeeded_jobs["items"]])
        self.assertNotIn(job_id, [j["job_id"] for j in queued_jobs["items"]])


if __name__ == "__main__":
    unittest.main()
