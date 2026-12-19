"""End-to-end unit and integration tests for the Enterprise Customer Support Chatbot."""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from app import create_app
from config import SETTINGS
from ml.language import detect_language
from ml.pii_guard import mask_pii
from ml.sentiment import analyze_sentiment
from services.event_bus import EventBus


class EnterpriseSupportChatbotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="support_test_"))
        self.db_path = self.tmp_dir / "test_support.db"
        self.model_path = self.tmp_dir / "intent_pipeline.joblib"
        self.app = create_app(
            db_path=str(self.db_path),
            confidence_threshold=0.65,
            model_path=str(self.model_path),
            enable_demo_endpoints=True,
        )
        self.admin_key = self.app.state.db.create_api_key(
            name="test-chatbot-admin",
            role="admin",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]
        self.client = TestClient(self.app)
        self.client.headers.update({"X-API-Key": self.admin_key})

    def tearDown(self) -> None:
        self.client.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_poor_grammar_and_personalization_autonomous_resolution(self) -> None:
        res = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-101",
                "message": "wer my pakage order 1002 not came yet pls hlp",
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["intent"]["intent"], "order_tracking_delay")
        self.assertEqual(data["status"], "resolved_auto")
        self.assertFalse(data["confidence"]["should_escalate"])
        self.assertGreaterEqual(data["confidence"]["score"], 0.65)
        # Personalized using order ORD-1002, BharatKart Plus VIP profile, and INR ₹500 credit
        bot_text = data["bot_message"]["text"]
        self.assertIn("ORD-1002", bot_text)
        self.assertIn("BharatKart Plus VIP", bot_text)
        self.assertIn("₹500.00", bot_text)
        self.assertTrue(data["trigger_survey"])

    def test_angry_customer_empathy_tuning_and_sentiment_trajectory(self) -> None:
        # Turn 1: angry message
        r1 = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-101",
                "message": "box came brokn item smashed i want my mony back wtf!!",
            },
        ).json()
        self.assertEqual(r1["intent"]["intent"], "refund_return")
        self.assertEqual(r1["sentiment"]["label"], "angry")
        self.assertEqual(r1["sentiment"]["recommended_tone"], "empathetic_deescalation")
        self.assertIn("sorry", r1["bot_message"]["text"].lower())

        # Turn 2: calm thank-you -> sentiment trajectory improves
        r2 = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-101",
                "conversation_id": r1["conversation_id"],
                "message": "Thanks, that helps a lot!",
            },
        ).json()
        self.assertEqual(r2["sentiment_trajectory"]["trajectory"], "improving")

    def test_confidence_escalation_and_full_live_agent_handoff(self) -> None:
        res = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "Someone made an unauthorized IMPS transfer of ₹2,50,000 from my account, I am calling my lawyer!",
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "escalated")
        self.assertTrue(data["confidence"]["should_escalate"])
        self.assertLess(data["confidence"]["score"], 0.65)
        self.assertIsNotNone(data["handoff"])

        handoff_id = data["handoff"]["handoff_id"]
        # Verify handoff queue contains complete context
        q = self.client.get("/api/v1/handoffs").json()["items"]
        self.assertEqual(len(q), 1)
        ho = q[0]
        self.assertEqual(ho["handoff_id"], handoff_id)
        self.assertEqual(ho["customer_profile"]["customer_id"], "CUST-301")
        self.assertGreaterEqual(len(ho["transcript"]), 2)
        self.assertIn("fraud_unauthorized_wire", ho["issue_classification"])
        self.assertTrue(len(ho["suggested_resolution"]) > 10)

        # Agent claims, replies, and resolves ticket
        claim = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/claim",
            json={"agent_name": "Agent Mia"},
        )
        self.assertEqual(claim.status_code, 200)
        self.assertEqual(claim.json()["handoff"]["status"], "claimed")

        reply = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/reply",
            json={
                "agent_name": "Agent Mia",
                "reply_text": "We have locked outbound wires and initiated your fraud recovery claim.",
                "resolve_ticket": True,
            },
        )
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["handoff"]["status"], "resolved")

    def test_proactive_outreach_detection(self) -> None:
        res = self.client.post("/api/v1/proactive/scan", json={})
        self.assertEqual(res.status_code, 200)
        alerts = res.json()["new_alerts"]
        issue_types = {a["issue_type"] for a in alerts}
        self.assertIn("delayed_delivery", issue_types)
        self.assertIn("failed_payment", issue_types)
        self.assertIn("network_degradation", issue_types)
        # Ensure localized Hindi proactive message with ₹ was generated for CUST-102 (Rajesh Verma)
        hi_alerts = [a for a in alerts if a["customer_id"] == "CUST-102"]
        self.assertEqual(hi_alerts[0]["language"], "hi")
        self.assertIn("नमस्ते Rajesh", hi_alerts[0]["outreach_message"])

        # Ensure localized Bengali proactive message with ₹ was generated for CUST-103 (Sourav Chatterjee)
        bn_alerts = [a for a in alerts if a["customer_id"] == "CUST-103"]
        self.assertEqual(bn_alerts[0]["language"], "bn")
        self.assertIn("নমস্কার Sourav", bn_alerts[0]["outreach_message"])

        # Replying 'retry' to the proactive failed-payment conversation resolves autonomously
        follow_up = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-102",
                "conversation_id": hi_alerts[0]["conversation_id"],
                "message": "retry",
            },
        ).json()
        self.assertEqual(follow_up["intent"]["intent"], "payment_failed")
        self.assertEqual(follow_up["status"], "resolved_auto")
        self.assertIn("upi-retry", follow_up["bot_message"]["text"])

    def test_multilingual_detection_and_response(self) -> None:
        samples = [
            ("Donde esta mi paquete? Mi pedido no ha llegado todavia.", "es", "CUST-102"),
            ("Ma carte a ete debitee deux fois pour le meme achat.", "fr", "CUST-301"),
            ("मेरा यूपीआई पेमेंट फेल हो गया है, कृपया मदद करें", "hi", "CUST-102"),
            ("আমার অর্ডার এখনো আসেনি, প্যাকেজ কোথায়?", "bn", "CUST-103"),
        ]
        for text, expected_lang, cust_id in samples:
            lang, _ = detect_language(text)
            self.assertEqual(lang, expected_lang)
            resp = self.client.post(
                "/api/v1/chat",
                json={"customer_id": cust_id, "message": text},
            ).json()
            self.assertEqual(resp["language"], expected_lang)

    def test_survey_feedback_and_model_retraining_loop(self) -> None:
        chat = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-201",
                "message": "netwrk down no signl since mornin cant make calls",
            },
        ).json()
        conv_id = chat["conversation_id"]

        srv = self.client.post(
            "/api/v1/surveys",
            json={
                "conversation_id": conv_id,
                "csat_score": 5,
                "resolved_confirmed": True,
                "comment": "Fixed quickly!",
            },
        )
        self.assertEqual(srv.status_code, 200)
        self.assertIsNotNone(srv.json()["feedback_recorded"])

        retrain = self.client.post("/api/v1/model/retrain", json={})
        self.assertEqual(retrain.status_code, 202)
        job_id = retrain.json()["job_id"]
        job_data = None
        for _ in range(20):
            job_resp = self.client.get(f"/api/v1/jobs/{job_id}")
            self.assertEqual(job_resp.status_code, 200)
            job_data = job_resp.json()
            if job_data["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.05)
        assert job_data is not None
        self.assertEqual(job_data["status"], "succeeded")
        self.assertGreaterEqual(job_data["result"]["newly_incorporated"], 1)
        self.assertGreaterEqual(job_data["result"]["model_stats"]["feedback_samples_incorporated"], 1)

    def test_sentiment_helper_detects_urgency_and_anger(self) -> None:
        s = analyze_sentiment("THIS IS UNACCEPTABLE!! FIX NOW!!")
        self.assertEqual(s.label, "angry")
        self.assertGreaterEqual(s.anger_score, 0.55)

    def test_pii_masking_guardrail_and_persistence(self) -> None:
        raw = "my card 4532-8910-2234-4821 lost block it pan ABCDE1234F aadhaar 1234-5678-9012 otp 982145"
        masked = mask_pii(raw)
        self.assertIn("XXXX-XXXX-XXXX-4821", masked.masked_text)
        self.assertIn("[PAN-REDACTED]", masked.masked_text)
        self.assertIn("[AADHAAR-REDACTED]", masked.masked_text)
        self.assertIn("[OTP-REDACTED]", masked.masked_text)
        self.assertNotIn("ABCDE1234F", masked.masked_text)
        self.assertNotIn("982145", masked.masked_text)

        # Ensure ₹2,50,000 is not treated as Aadhaar/card
        inr_res = mask_pii("unauthorized IMPS transfer of ₹2,50,000")
        self.assertEqual(inr_res.redactions, [])
        self.assertIn("₹2,50,000", inr_res.masked_text)

        # Verify persisted message in /api/v1/chat stores redacted text
        resp = self.client.post(
            "/api/v1/chat",
            json={"customer_id": "CUST-301", "message": raw},
        ).json()
        self.assertIn("CARD_NUMBER", resp["pii_redactions"])
        self.assertIn("PAN", resp["pii_redactions"])
        self.assertNotIn("ABCDE1234F", resp["user_message"]["text"])

    def test_threshold_tuning_event_bus_and_demo_reset(self) -> None:
        # Update confidence threshold dynamically
        th = self.client.post("/api/v1/settings/threshold", json={"confidence_threshold": 0.92})
        self.assertEqual(th.status_code, 200)
        self.assertEqual(th.json()["confidence_threshold"], 0.92)

        # Verify event bus publishes events to subscribers
        bus = EventBus()
        q = bus.subscribe()
        bus.publish("chat_message", {"conversation_id": "CONV-TEST"})
        ev_type, payload = q.get_nowait()
        self.assertEqual(ev_type, "chat_message")
        self.assertEqual(payload["conversation_id"], "CONV-TEST")
        bus.unsubscribe(q)

        # Create a chat then reset demo data
        self.client.post("/api/v1/chat", json={"customer_id": "CUST-101", "message": "where is my order?"})
        reset_res = self.client.post("/api/v1/demo/reset", json={})
        self.assertEqual(reset_res.status_code, 200)
        analytics = self.client.get("/api/v1/analytics").json()
        self.assertEqual(analytics["summary"]["total_conversations"], 0)
        self.assertGreaterEqual(len(reset_res.json()["customers"]), 5)


if __name__ == "__main__":
    unittest.main()
