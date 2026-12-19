"""Unit and integration tests for Phase 4 (RT-01 async SSE, RT-02 async jobs, RT-03 webhooks)."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import httpx
from fastapi.testclient import TestClient

from api.app import create_app
from config import SETTINGS
from ml.intent_model import IntentClassifier
from services.event_bus import EventBus
from services.webhook_service import sign_webhook_payload


class RealtimeAndWebhookTests(unittest.TestCase):
    """Comprehensive tests covering RT-01, RT-02, and RT-03 behaviors."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="rt_wh_test_"))
        self.db_path = self.tmp_dir / "test_realtime.db"
        self.model_path = self.tmp_dir / "intent_pipeline.joblib"
        self.app = create_app(
            db_path=str(self.db_path),
            confidence_threshold=0.65,
            model_path=str(self.model_path),
            enable_demo_endpoints=True,
        )
        self.admin_key = self.app.state.db.create_api_key(
            name="rt-admin",
            role="admin",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]
        self.agent_key = self.app.state.db.create_api_key(
            name="rt-agent",
            role="agent",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]
        self.cust101_key = self.app.state.db.create_api_key(
            name="rt-cust-101",
            role="customer",
            customer_id="CUST-101",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]
        self.client = TestClient(self.app)
        self._extra_clients: list[TestClient] = []

    def tearDown(self) -> None:
        for extra in self._extra_clients:
            extra.close()
        self.client.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _headers(self, key: str) -> dict[str, str]:
        return {"X-API-Key": key}

    def _make_isolated_app(
        self,
        name: str,
        *,
        webhook_transport: httpx.AsyncBaseTransport | None = None,
    ) -> tuple[Any, TestClient, dict[str, str]]:
        app = create_app(
            db_path=str(self.tmp_dir / f"{name}.db"),
            confidence_threshold=0.65,
            model_path=str(self.model_path),
            enable_demo_endpoints=True,
            webhook_transport=webhook_transport,
        )
        keys = {
            "admin": app.state.db.create_api_key(
                name=f"{name}-admin",
                role="admin",
                pepper=SETTINGS.api_key_pepper,
            )["api_key"],
            "agent": app.state.db.create_api_key(
                name=f"{name}-agent",
                role="agent",
                pepper=SETTINGS.api_key_pepper,
            )["api_key"],
            "customer": app.state.db.create_api_key(
                name=f"{name}-cust-101",
                role="customer",
                customer_id="CUST-101",
                pepper=SETTINGS.api_key_pepper,
            )["api_key"],
        }
        client = TestClient(app)
        self._extra_clients.append(client)
        return app, client, keys

    # --- RT-01: Async EventBus & Scoped SSE Streaming ---
    def test_rt01_event_bus_async_fanout_overflow_isolation_keepalive_and_cleanup(self) -> None:
        bus = EventBus()

        async def _exercise_async_stream() -> None:
            gen = bus.stream_async(heartbeat_seconds=0.05, customer_id="CUST-101")
            first_frame = await anext(gen)
            self.assertIn("event: connected", first_frame)
            self.assertIn('"status": "live"', first_frame)
            self.assertEqual(len(bus._async_subscribers), 1)

            # Idle stream emits keepalive frame on timeout
            keepalive = await anext(gen)
            self.assertEqual(keepalive, ": keepalive\n\n")

            # Cross-thread publish filters non-matching customer & untargeted events
            def _publish_filtered() -> None:
                bus.publish("chat_message", {"customer_id": "CUST-201", "conversation_id": "CONV-201"})
                bus.publish("threshold_updated", {"confidence_threshold": 0.85})
                bus.publish("chat_message", {"customer_id": "CUST-101", "conversation_id": "CONV-101"})

            t_filter = threading.Thread(target=_publish_filtered)
            t_filter.start()
            t_filter.join()

            delivered = await asyncio.wait_for(anext(gen), timeout=1.0)
            self.assertIn("event: chat_message", delivered)
            self.assertIn("CONV-101", delivered)
            self.assertNotIn("CONV-201", delivered)
            self.assertNotIn("threshold_updated", delivered)

            # Queue overflow (maxsize=100) evicts oldest events without blocking publisher
            def _publish_burst() -> None:
                for idx in range(120):
                    bus.publish("chat_message", {"customer_id": "CUST-101", "idx": idx})

            t_burst = threading.Thread(target=_publish_burst)
            t_burst.start()
            t_burst.join()
            await asyncio.sleep(0.05)

            indices: list[int] = []
            for _ in range(100):
                frame = await asyncio.wait_for(anext(gen), timeout=1.0)
                data_lines = [ln for ln in frame.splitlines() if ln.startswith("data: ")]
                self.assertEqual(len(data_lines), 1)
                indices.append(json.loads(data_lines[0][6:])["idx"])

            self.assertEqual(len(indices), 100)
            self.assertGreaterEqual(indices[0], 20)
            self.assertEqual(indices[-1], 119)

            await gen.aclose()

        asyncio.run(_exercise_async_stream())
        self.assertEqual(len(bus._async_subscribers), 0)

        # Backward compatibility: sync subscribe() / stream() / unsubscribe() still work
        sync_q = bus.subscribe()
        sync_gen = bus.stream(heartbeat_seconds=0.05, customer_id="CUST-101")
        self.assertIn("event: connected", next(sync_gen))
        bus.publish("chat_message", {"customer_id": "CUST-101", "via": "sync"})
        ev_type, ev_payload = sync_q.get_nowait()
        self.assertEqual(ev_type, "chat_message")
        self.assertEqual(ev_payload["via"], "sync")
        sync_frame = next(sync_gen)
        self.assertIn('"via": "sync"', sync_frame)
        bus.unsubscribe(sync_q)
        sync_gen.close()
        self.assertEqual(len(bus._subscribers), 0)

    def test_rt01_http_stream_customer_isolation_and_disconnect_cleanup(self) -> None:
        started = time.monotonic()
        with self.client.stream(
            "GET",
            "/api/v1/stream",
            headers=self._headers(self.cust101_key),
        ) as stream_resp:
            self.assertEqual(stream_resp.status_code, 200)
            self.assertIn("text/event-stream", stream_resp.headers.get("content-type", ""))
            lines_iter = stream_resp.iter_lines()

            connected_event = next(lines_iter)
            connected_data = next(lines_iter)
            event_str = connected_event.decode("utf-8") if isinstance(connected_event, bytes) else connected_event
            data_str = connected_data.decode("utf-8") if isinstance(connected_data, bytes) else connected_data
            self.assertIn("event: connected", event_str)
            self.assertIn('"status": "live"', data_str)

            self.app.state.event_bus.publish(
                "chat_message",
                {"customer_id": "CUST-201", "conversation_id": "CONV-SECRET-201"},
            )
            self.app.state.event_bus.publish(
                "threshold_updated",
                {"confidence_threshold": 0.90},
            )
            self.app.state.event_bus.publish(
                "proactive_alert",
                {"customer_id": "CUST-101", "count": 2},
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

        elapsed = time.monotonic() - started
        self.assertEqual(len(self.app.state.event_bus._async_subscribers), 0)
        self.assertLess(elapsed, 5.0)

    # --- RT-02: Non-Blocking Retraining Jobs & Concurrent Model Swap ---
    def test_rt02_retrain_202_job_polling_pagination_rbac_and_missing_404(self) -> None:
        # RBAC check: customer and agent get 403 FORBIDDEN on retrain and job routes
        for key in (self.cust101_key, self.agent_key):
            retrain_forbidden = self.client.post(
                "/api/v1/model/retrain",
                headers=self._headers(key),
                json={},
            )
            self.assertEqual(retrain_forbidden.status_code, 403)
            self.assertEqual(retrain_forbidden.json()["error"]["code"], "FORBIDDEN")

            list_forbidden = self.client.get("/api/v1/jobs", headers=self._headers(key))
            self.assertEqual(list_forbidden.status_code, 403)
            self.assertEqual(list_forbidden.json()["error"]["code"], "FORBIDDEN")

            get_forbidden = self.client.get("/api/v1/jobs/JOB-ANY", headers=self._headers(key))
            self.assertEqual(get_forbidden.status_code, 403)
            self.assertEqual(get_forbidden.json()["error"]["code"], "FORBIDDEN")

        # Seed a chat + survey with corrected_intent so retrain incorporates feedback
        chat_resp = self.client.post(
            "/api/v1/chat",
            headers=self._headers(self.admin_key),
            json={
                "customer_id": "CUST-201",
                "message": "netwrk down no signl since mornin cant make calls",
            },
        )
        self.assertEqual(chat_resp.status_code, 200)
        conv_id = chat_resp.json()["conversation_id"]

        srv_resp = self.client.post(
            "/api/v1/surveys",
            headers=self._headers(self.admin_key),
            json={
                "conversation_id": conv_id,
                "csat_score": 5,
                "resolved_confirmed": True,
                "comment": "Fixed quickly!",
                "corrected_intent": "network_outage",
            },
        )
        self.assertEqual(srv_resp.status_code, 200)

        retrain_resp = self.client.post(
            "/api/v1/model/retrain",
            headers=self._headers(self.admin_key),
            json={},
        )
        self.assertEqual(retrain_resp.status_code, 202)
        retrain_body = retrain_resp.json()
        self.assertEqual(retrain_body["status"], "queued")
        job_id = retrain_body["job_id"]
        self.assertTrue(job_id)

        job_data: dict[str, Any] | None = None
        for _ in range(30):
            poll_resp = self.client.get(
                f"/api/v1/jobs/{job_id}",
                headers=self._headers(self.admin_key),
            )
            self.assertEqual(poll_resp.status_code, 200)
            job_data = poll_resp.json()
            if job_data["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.05)

        assert job_data is not None
        self.assertEqual(job_data["status"], "succeeded")
        self.assertIsNotNone(job_data["result"])
        self.assertGreaterEqual(job_data["result"]["newly_incorporated"], 1)
        self.assertGreaterEqual(job_data["result"]["model_stats"]["feedback_samples_incorporated"], 1)

        page_resp = self.client.get(
            "/api/v1/jobs?limit=5&offset=0",
            headers=self._headers(self.admin_key),
        )
        self.assertEqual(page_resp.status_code, 200)
        page_body = page_resp.json()
        self.assertEqual(page_body["limit"], 5)
        self.assertEqual(page_body["offset"], 0)
        self.assertGreaterEqual(page_body["total"], 1)
        self.assertIn(job_id, [item["job_id"] for item in page_body["items"]])

        missing_resp = self.client.get(
            "/api/v1/jobs/JOB-DOESNOTEXIST",
            headers=self._headers(self.admin_key),
        )
        self.assertEqual(missing_resp.status_code, 404)
        self.assertEqual(missing_resp.json()["error"]["code"], "ENTITY_NOT_FOUND")

    def test_rt02_job_service_failure_transition_and_event_publish(self) -> None:
        bus = self.app.state.event_bus
        sub_q = bus.subscribe()
        try:
            job = self.app.state.job_service.enqueue_retrain_job(created_by_key_id="KEY-TEST")
            job_id = job["job_id"]
            with patch.object(
                self.app.state.survey_service,
                "retrain_from_feedback",
                side_effect=RuntimeError("simulated training error"),
            ):
                updated = self.app.state.job_service.run_retrain_job(job_id)

            assert updated is not None
            self.assertEqual(updated["status"], "failed")
            self.assertIn("simulated training error", updated["error_message"])

            fetched = self.client.get(
                f"/api/v1/jobs/{job_id}",
                headers=self._headers(self.admin_key),
            )
            self.assertEqual(fetched.status_code, 200)
            self.assertEqual(fetched.json()["status"], "failed")
            self.assertIn("simulated training error", fetched.json()["error_message"])

            events: list[tuple[str, dict[str, Any]]] = []
            while not sub_q.empty():
                events.append(sub_q.get_nowait())
            failed_events = [
                payload
                for ev_type, payload in events
                if ev_type == "model_retrain_failed" and payload.get("job_id") == job_id
            ]
            self.assertEqual(len(failed_events), 1)
            self.assertIn("simulated training error", failed_events[0]["error_message"])
        finally:
            bus.unsubscribe(sub_q)

    def test_rt02_concurrent_intent_predict_during_train(self) -> None:
        clf = IntentClassifier(model_path=self.tmp_dir / "concurrent_intent.joblib")
        feedback = [
            {
                "user_text": "where is my order tracking update",
                "corrected_intent": "order_tracking_delay",
            }
        ]
        with ThreadPoolExecutor(max_workers=6) as pool:
            train_future = pool.submit(clf.train, feedback)
            predict_futures = [
                pool.submit(clf.predict, "wer my pakage order 1002 not came yet")
                for _ in range(20)
            ]
            train_stats = train_future.result()
            predictions = [fut.result() for fut in predict_futures]

        self.assertGreaterEqual(train_stats["feedback_samples_incorporated"], 1)
        self.assertEqual(len(predictions), 20)
        for pred in predictions:
            self.assertIsInstance(pred["intent"], str)
            self.assertTrue(pred["intent"])
            self.assertIsInstance(pred["probability"], float)
            self.assertGreater(pred["probability"], 0.0)
            self.assertTrue(pred["top_candidates"])

        current_stats = clf.get_training_stats()
        self.assertIsInstance(current_stats, dict)
        self.assertGreaterEqual(current_stats["feedback_samples_incorporated"], 1)

    # --- RT-03: Outbound Webhooks, SSRF, HMAC-SHA256, Retries & Triggers ---
    def test_rt03_webhook_crud_secret_redaction_validation_and_rbac(self) -> None:
        # Customer and agent receive 403 FORBIDDEN on all webhook routes
        for key in (self.cust101_key, self.agent_key):
            for method, path, body in (
                ("POST", "/api/v1/webhooks", {"url": "https://hooks.example.test/rbac", "events": ["survey.submitted"]}),
                ("GET", "/api/v1/webhooks", None),
                ("DELETE", "/api/v1/webhooks/WH-ANY", None),
                ("GET", "/api/v1/webhooks/WH-ANY/deliveries", None),
            ):
                resp = self.client.request(method, path, headers=self._headers(key), json=body)
                self.assertEqual(resp.status_code, 403)
                self.assertEqual(resp.json()["error"]["code"], "FORBIDDEN")

        # Admin creates webhook -> 201 with whsec_ secret
        create_resp = self.client.post(
            "/api/v1/webhooks",
            headers=self._headers(self.admin_key),
            json={
                "url": "https://hooks.example.test/events",
                "events": ["survey.submitted", "handoff.escalated"],
                "description": "Primary event consumer",
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        created = create_resp.json()
        webhook_id = created["webhook_id"]
        self.assertTrue(created["secret"].startswith("whsec_"))
        self.assertEqual(created["events"], ["survey.submitted", "handoff.escalated"])
        self.assertTrue(created["is_active"])

        # List omits secret
        list_resp = self.client.get("/api/v1/webhooks", headers=self._headers(self.admin_key))
        self.assertEqual(list_resp.status_code, 200)
        items = list_resp.json()["items"]
        matched = [item for item in items if item["webhook_id"] == webhook_id]
        self.assertEqual(len(matched), 1)
        self.assertNotIn("secret", matched[0])

        # Invalid event name -> 422 REQUEST_VALIDATION_ERROR
        bad_event_resp = self.client.post(
            "/api/v1/webhooks",
            headers=self._headers(self.admin_key),
            json={
                "url": "https://hooks.example.test/bad-event",
                "events": ["unknown.event"],
            },
        )
        self.assertEqual(bad_event_resp.status_code, 422)
        self.assertEqual(bad_event_resp.json()["error"]["code"], "REQUEST_VALIDATION_ERROR")

        # Delete webhook -> 200, subsequent delete/deliveries -> 404
        del_resp = self.client.delete(
            f"/api/v1/webhooks/{webhook_id}",
            headers=self._headers(self.admin_key),
        )
        self.assertEqual(del_resp.status_code, 200)
        self.assertTrue(del_resp.json()["deleted"])
        self.assertEqual(del_resp.json()["webhook_id"], webhook_id)

        del_again = self.client.delete(
            f"/api/v1/webhooks/{webhook_id}",
            headers=self._headers(self.admin_key),
        )
        self.assertEqual(del_again.status_code, 404)
        self.assertEqual(del_again.json()["error"]["code"], "ENTITY_NOT_FOUND")

        deliv_missing = self.client.get(
            f"/api/v1/webhooks/{webhook_id}/deliveries",
            headers=self._headers(self.admin_key),
        )
        self.assertEqual(deliv_missing.status_code, 404)
        self.assertEqual(deliv_missing.json()["error"]["code"], "ENTITY_NOT_FOUND")

    def test_rt03_ssrf_blocking_and_no_redirect_enforcement(self) -> None:
        blocked_urls = [
            "http://127.0.0.1:8080/hook",
            "http://localhost/hook",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/hook",
            "http://192.168.1.50/hook",
            "http://[::1]/hook",
            "file:///etc/passwd",
        ]
        for bad_url in blocked_urls:
            resp = self.client.post(
                "/api/v1/webhooks",
                headers=self._headers(self.admin_key),
                json={"url": bad_url, "events": ["survey.submitted"]},
            )
            self.assertEqual(resp.status_code, 400, f"Expected SSRF block for {bad_url}: {resp.text}")
            self.assertEqual(resp.json()["error"]["code"], "DOMAIN_VALIDATION_ERROR")

        seen_requests: list[str] = []

        def _redirect_handler(request: httpx.Request) -> httpx.Response:
            seen_requests.append(str(request.url))
            return httpx.Response(
                302,
                headers={"Location": "http://169.254.169.254/latest/meta-data/"},
            )

        _, iso_client, keys = self._make_isolated_app(
            "ssrf_redirect",
            webhook_transport=httpx.MockTransport(_redirect_handler),
        )
        wh_resp = iso_client.post(
            "/api/v1/webhooks",
            headers=self._headers(keys["admin"]),
            json={"url": "https://hooks.example.test/redirect", "events": ["survey.submitted"]},
        )
        self.assertEqual(wh_resp.status_code, 201)
        wh_id = wh_resp.json()["webhook_id"]

        chat_resp = iso_client.post(
            "/api/v1/chat",
            headers=self._headers(keys["admin"]),
            json={"customer_id": "CUST-101", "message": "where is my order 1002?"},
        )
        conv_id = chat_resp.json()["conversation_id"]
        srv_resp = iso_client.post(
            "/api/v1/surveys",
            headers=self._headers(keys["admin"]),
            json={"conversation_id": conv_id, "csat_score": 5, "resolved_confirmed": True},
        )
        self.assertEqual(srv_resp.status_code, 200)

        self.assertEqual(len(seen_requests), 1)
        deliveries = iso_client.get(
            f"/api/v1/webhooks/{wh_id}/deliveries",
            headers=self._headers(keys["admin"]),
        ).json()["items"]
        self.assertEqual(len(deliveries), 1)
        self.assertEqual(deliveries[0]["status"], "failed")
        self.assertEqual(deliveries[0]["http_status"], 302)

    def test_rt03_hmac_signature_5xx_retry_and_delivery_log(self) -> None:
        captured: list[tuple[dict[str, str], bytes]] = []
        status_sequence = [500, 502, 200]

        def _retry_handler(request: httpx.Request) -> httpx.Response:
            idx = len(captured)
            captured.append(({k.lower(): v for k, v in request.headers.items()}, request.content))
            code = status_sequence[idx] if idx < len(status_sequence) else 200
            return httpx.Response(code, json={"attempt": idx + 1})

        _, iso_client, keys = self._make_isolated_app(
            "hmac_retry",
            webhook_transport=httpx.MockTransport(_retry_handler),
        )
        wh_resp = iso_client.post(
            "/api/v1/webhooks",
            headers=self._headers(keys["admin"]),
            json={"url": "https://hooks.example.test/retry", "events": ["survey.submitted"]},
        )
        self.assertEqual(wh_resp.status_code, 201)
        wh_id = wh_resp.json()["webhook_id"]
        secret = wh_resp.json()["secret"]

        chat_resp = iso_client.post(
            "/api/v1/chat",
            headers=self._headers(keys["admin"]),
            json={"customer_id": "CUST-101", "message": "where is my order 1002?"},
        )
        conv_id = chat_resp.json()["conversation_id"]
        srv_resp = iso_client.post(
            "/api/v1/surveys",
            headers=self._headers(keys["admin"]),
            json={"conversation_id": conv_id, "csat_score": 4, "resolved_confirmed": True},
        )
        self.assertEqual(srv_resp.status_code, 200)

        self.assertEqual(len(captured), 3)
        for headers, raw_body in captured:
            self.assertEqual(headers["x-resolveai-event"], "survey.submitted")
            self.assertTrue(headers["x-resolveai-delivery-id"].startswith("WHD-"))
            ts_int = int(headers["x-resolveai-timestamp"])
            expected_sig = (
                "sha256="
                + hmac.new(
                    secret.encode("utf-8"),
                    f"{ts_int}.".encode("utf-8") + raw_body,
                    hashlib.sha256,
                ).hexdigest()
            )
            self.assertEqual(headers["x-resolveai-signature"], expected_sig)
            self.assertEqual(
                headers["x-resolveai-signature"],
                sign_webhook_payload(secret, ts_int, raw_body),
            )

        deliveries = iso_client.get(
            f"/api/v1/webhooks/{wh_id}/deliveries",
            headers=self._headers(keys["admin"]),
        ).json()["items"]
        self.assertEqual(len(deliveries), 1)
        self.assertEqual(deliveries[0]["attempts"], 3)
        self.assertEqual(deliveries[0]["status"], "succeeded")
        self.assertEqual(deliveries[0]["http_status"], 200)

    def test_rt03_all_four_domain_event_triggers_and_no_duplicate_escalation(self) -> None:
        recorded: list[dict[str, Any]] = []

        def _capture_handler(request: httpx.Request) -> httpx.Response:
            headers = {k.lower(): v for k, v in request.headers.items()}
            recorded.append(
                {
                    "event": headers["x-resolveai-event"],
                    "delivery_id": headers["x-resolveai-delivery-id"],
                    "timestamp": int(headers["x-resolveai-timestamp"]),
                    "signature": headers["x-resolveai-signature"],
                    "raw_body": request.content,
                    "body": json.loads(request.content.decode("utf-8")),
                }
            )
            return httpx.Response(200, json={"ok": True})

        _, iso_client, keys = self._make_isolated_app(
            "all_triggers",
            webhook_transport=httpx.MockTransport(_capture_handler),
        )
        wh_resp = iso_client.post(
            "/api/v1/webhooks",
            headers=self._headers(keys["admin"]),
            json={
                "url": "https://hooks.example.test/all-events",
                "events": [
                    "handoff.escalated",
                    "handoff.resolved",
                    "proactive.alert_created",
                    "survey.submitted",
                ],
            },
        )
        self.assertEqual(wh_resp.status_code, 201)
        wh_id = wh_resp.json()["webhook_id"]
        secret = wh_resp.json()["secret"]

        # 1. handoff.escalated emitted once on initial escalation, NOT on follow-up turn
        esc_turn = iso_client.post(
            "/api/v1/chat",
            headers=self._headers(keys["admin"]),
            json={
                "customer_id": "CUST-301",
                "message": "Someone made an unauthorized IMPS transfer of ₹2,50,000 from my account, I am calling my lawyer!",
            },
        )
        self.assertEqual(esc_turn.status_code, 200)
        esc_data = esc_turn.json()
        self.assertEqual(esc_data["status"], "escalated")
        esc_conv_id = esc_data["conversation_id"]
        handoff_id = esc_data["handoff"]["handoff_id"]

        escalated_events = [r for r in recorded if r["event"] == "handoff.escalated"]
        self.assertEqual(len(escalated_events), 1)
        self.assertEqual(escalated_events[0]["body"]["data"]["handoff_id"], handoff_id)

        follow_up = iso_client.post(
            "/api/v1/chat",
            headers=self._headers(keys["admin"]),
            json={
                "customer_id": "CUST-301",
                "conversation_id": esc_conv_id,
                "message": "Any update on my escalated case?",
            },
        )
        self.assertEqual(follow_up.status_code, 200)
        self.assertEqual(len([r for r in recorded if r["event"] == "handoff.escalated"]), 1)

        # 2. handoff.resolved emitted only when resolve_ticket=True
        partial_reply = iso_client.post(
            f"/api/v1/handoffs/{handoff_id}/reply",
            headers=self._headers(keys["agent"]),
            json={
                "agent_name": "Agent Mia",
                "reply_text": "Investigating this now.",
                "resolve_ticket": False,
            },
        )
        self.assertEqual(partial_reply.status_code, 200)
        self.assertEqual(len([r for r in recorded if r["event"] == "handoff.resolved"]), 0)

        final_reply = iso_client.post(
            f"/api/v1/handoffs/{handoff_id}/reply",
            headers=self._headers(keys["agent"]),
            json={
                "agent_name": "Agent Mia",
                "reply_text": "Case resolved and wire locked.",
                "resolve_ticket": True,
                "resolution_notes": "Verified fraud claim.",
            },
        )
        self.assertEqual(final_reply.status_code, 200)
        resolved_events = [r for r in recorded if r["event"] == "handoff.resolved"]
        self.assertEqual(len(resolved_events), 1)
        self.assertEqual(resolved_events[0]["body"]["data"]["handoff_id"], handoff_id)

        # 3. proactive.alert_created emitted once per newly created alert (0 on duplicate scan)
        scan_1 = iso_client.post(
            "/api/v1/proactive/scan",
            headers=self._headers(keys["agent"]),
            json={},
        )
        self.assertEqual(scan_1.status_code, 200)
        new_alerts = scan_1.json()["new_alerts"]
        self.assertGreaterEqual(len(new_alerts), 1)
        proactive_events = [r for r in recorded if r["event"] == "proactive.alert_created"]
        self.assertEqual(len(proactive_events), len(new_alerts))

        scan_2 = iso_client.post(
            "/api/v1/proactive/scan",
            headers=self._headers(keys["agent"]),
            json={},
        )
        self.assertEqual(scan_2.status_code, 200)
        self.assertEqual(scan_2.json()["new_alerts"], [])
        self.assertEqual(
            len([r for r in recorded if r["event"] == "proactive.alert_created"]),
            len(new_alerts),
        )

        # 4. survey.submitted emitted when survey is submitted
        auto_chat = iso_client.post(
            "/api/v1/chat",
            headers=self._headers(keys["customer"]),
            json={"customer_id": "CUST-101", "message": "wer my pakage order 1002 not came yet"},
        )
        self.assertEqual(auto_chat.status_code, 200)
        auto_conv_id = auto_chat.json()["conversation_id"]
        srv_resp = iso_client.post(
            "/api/v1/surveys",
            headers=self._headers(keys["customer"]),
            json={
                "conversation_id": auto_conv_id,
                "csat_score": 5,
                "resolved_confirmed": True,
                "comment": "Great help",
            },
        )
        self.assertEqual(srv_resp.status_code, 200)
        survey_events = [r for r in recorded if r["event"] == "survey.submitted"]
        self.assertEqual(len(survey_events), 1)
        self.assertEqual(survey_events[0]["body"]["data"]["survey"]["conversation_id"], auto_conv_id)

        # Verify every recorded signature and delivery row
        for entry in recorded:
            self.assertEqual(
                entry["signature"],
                sign_webhook_payload(secret, entry["timestamp"], entry["raw_body"]),
            )

        deliveries = iso_client.get(
            f"/api/v1/webhooks/{wh_id}/deliveries?limit=50",
            headers=self._headers(keys["admin"]),
        ).json()
        self.assertEqual(deliveries["total"], len(recorded))
        self.assertTrue(all(d["status"] == "succeeded" for d in deliveries["items"]))


if __name__ == "__main__":
    unittest.main()
