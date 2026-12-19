"""Domain workflow, multilingual, PII, external LLM, and API edge-case coverage tests (TEST-01)."""

from __future__ import annotations

import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from api.app import create_app
from config import SETTINGS
from ml.language import detect_language
from ml.llm_adapter import ResponseAdapter
from ml.pii_guard import mask_pii
from ml.sentiment import analyze_sentiment
from services.workflow_engine import WorkflowEngine


class DomainAndEdgeCoverageTests(unittest.TestCase):
    """Closes remaining TESTING.md domain, language, PII, LLM, and validation edge gaps."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="domain_cov_test_"))
        self.db_path = self.tmp_dir / "domain_cov.db"
        self.model_path = self.tmp_dir / "intent_pipeline.joblib"
        self.app = create_app(
            db_path=str(self.db_path),
            confidence_threshold=0.65,
            model_path=str(self.model_path),
            enable_demo_endpoints=True,
        )
        self.admin_key = self.app.state.db.create_api_key(
            name="domain-cov-admin",
            role="admin",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]
        self.client = TestClient(self.app)
        self.client.headers.update({"X-API-Key": self.admin_key})

    def tearDown(self) -> None:
        self.client.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_remaining_autonomous_workflows_and_fallback(self) -> None:
        # 1. sim_activation (CUST-201)
        sim_resp = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-201",
                "message": "new sim card not activatin error code 402",
            },
        )
        self.assertEqual(sim_resp.status_code, 200)
        sim_data = sim_resp.json()
        self.assertEqual(sim_data["intent"]["intent"], "sim_activation")
        self.assertEqual(sim_data["status"], "resolved_auto")
        self.assertIn("LPA:1$esim.bharattel.in$", sim_data["bot_message"]["text"])

        cust_201 = self.client.get("/api/v1/customers/CUST-201").json()["customer"]
        sub_551 = next(r for r in cust_201["records"] if r["record_id"] == "SUB-TL-551")
        self.assertEqual(sub_551["status"], "ESIM_PROVISIONED")

        # 2. duplicate_charge_dispute (CUST-301)
        dup_resp = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "My RuPay credit card was charged twice for the same transaction.",
            },
        )
        self.assertEqual(dup_resp.status_code, 200)
        dup_data = dup_resp.json()
        self.assertEqual(dup_data["intent"]["intent"], "duplicate_charge_dispute")
        self.assertEqual(dup_data["status"], "resolved_auto")

        cust_301_after_dup = self.client.get("/api/v1/customers/CUST-301").json()["customer"]
        txn_8841 = next(
            r for r in cust_301_after_dup["records"] if r["record_id"] == "TXN-8841"
        )
        self.assertEqual(txn_8841["status"], "PROVISIONAL_CREDIT_ISSUED")
        self.assertEqual(txn_8841["payment_status"], "REVERSED_DUPLICATE")

        # 3. card_freeze_replacement (CUST-301)
        card_resp = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "I lost my debit card and need to freeze it and order a replacement.",
            },
        )
        self.assertEqual(card_resp.status_code, 200)
        card_data = card_resp.json()
        self.assertEqual(card_data["intent"]["intent"], "card_freeze_replacement")
        self.assertEqual(card_data["status"], "resolved_auto")

        cust_301_after_card = self.client.get("/api/v1/customers/CUST-301").json()["customer"]
        bank_rec = next(
            r
            for r in cust_301_after_card["records"]
            if r["record_type"] == "bank_transaction"
        )
        self.assertEqual(bank_rec["status"], "CARD_FROZEN_REPLACED")
        self.assertEqual(bank_rec["metadata"]["replacement_last4"], "9104")

        # 4. insurance_claim_status (CUST-301)
        clm_resp = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "What is the status of my motor insurance claim?",
            },
        )
        self.assertEqual(clm_resp.status_code, 200)
        clm_data = clm_resp.json()
        self.assertEqual(clm_data["intent"]["intent"], "insurance_claim_status")
        self.assertEqual(clm_data["status"], "resolved_auto")
        self.assertIn("CLM-8821", clm_data["bot_message"]["text"])

        # 5. legal_executive_escalation & WorkflowEngine fallback (resolved=False)
        esc_resp = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-101",
                "message": "I want to speak to a human manager right now or I will complain to the Consumer Forum and RBI Ombudsman.",
            },
        )
        self.assertEqual(esc_resp.status_code, 200)
        self.assertEqual(esc_resp.json()["status"], "escalated")

        customer = self.app.state.db.get_customer("CUST-101")
        assert customer is not None
        engine = WorkflowEngine(self.app.state.db)
        legal_res = engine.execute(
            intent="legal_executive_escalation",
            customer=customer,
            language="en",
            user_text="Speak to a human manager",
        )
        self.assertFalse(legal_res["resolved"])

        unknown_res = engine.execute(
            intent="unknown_custom_intent",
            customer=customer,
            language="en",
            user_text="Unrecognized request",
        )
        self.assertFalse(unknown_res["resolved"])

    def test_german_and_portuguese_end_to_end_chat(self) -> None:
        de_msg = "Wo bleibt mein Paket? Bestellung ist verspaetet."
        de_lang, _ = detect_language(de_msg)
        self.assertEqual(de_lang, "de")
        de_resp = self.client.post(
            "/api/v1/chat",
            json={"customer_id": "CUST-101", "message": de_msg},
        )
        self.assertEqual(de_resp.status_code, 200)
        de_data = de_resp.json()
        self.assertEqual(de_data["language"], "de")
        self.assertEqual(de_data["status"], "resolved_auto")
        self.assertIn("Bestellung", de_data["bot_message"]["text"])

        pt_msg = "Onde esta meu pacote? O pedido esta atrasado."
        pt_lang, _ = detect_language(pt_msg)
        self.assertEqual(pt_lang, "pt")
        pt_resp = self.client.post(
            "/api/v1/chat",
            json={"customer_id": "CUST-101", "message": pt_msg},
        )
        self.assertEqual(pt_resp.status_code, 200)
        pt_data = pt_resp.json()
        self.assertEqual(pt_data["language"], "pt")
        self.assertEqual(pt_data["status"], "resolved_auto")
        self.assertIn("pedido", pt_data["bot_message"]["text"])

    def test_plain_aadhaar_and_pin_cvv_pii_masking(self) -> None:
        raw = "aadhaar 123456789012 cvv 456 mpin: 1234 upi pin 987654 amount ₹2,50,000"
        res = mask_pii(raw)
        self.assertIn("AADHAAR", res.redactions)
        self.assertIn("PIN/CVV", res.redactions)
        self.assertIn("[AADHAAR-REDACTED]", res.masked_text)
        self.assertIn("[SECRET-REDACTED]", res.masked_text)
        for secret in ("123456789012", "456", "1234", "987654"):
            self.assertNotIn(secret, res.masked_text)
        self.assertIn("₹2,50,000", res.masked_text)

    def test_response_adapter_external_llm_and_fallback(self) -> None:
        customer = self.app.state.db.get_customer("CUST-101")
        assert customer is not None
        sentiment = analyze_sentiment("Where is my package?")
        action_summary = "Applied ₹500.00 courtesy delay credit to your wallet."

        class _FakeModels:
            def __init__(self, should_fail: bool = False) -> None:
                self.should_fail = should_fail

            def generate_content(self, *, model: str, contents: str) -> object:
                if self.should_fail:
                    raise RuntimeError("Gemini timeout")
                return types.SimpleNamespace(text="  Refined Gemini response  ")

        class _FakeClient:
            def __init__(self, api_key: str) -> None:
                self.api_key = api_key
                self.models = _FakeModels()

        fake_genai = types.SimpleNamespace(Client=_FakeClient)
        fake_google = types.SimpleNamespace(genai=fake_genai)

        with (
            patch.dict(sys.modules, {"google": fake_google, "google.genai": fake_genai}),
            patch.object(SETTINGS, "use_external_llm", True),
            patch.object(SETTINGS, "gemini_api_key", "test-key"),
        ):
            adapter = ResponseAdapter()
            self.assertEqual(
                adapter.active_backend,
                f"fine_tuned_llm:{SETTINGS.fine_tuned_model_id}",
            )
            polished = adapter.polish_response(
                customer=customer,
                language="en",
                sentiment=sentiment,
                action_summary=action_summary,
                rag_doc=None,
                should_escalate=False,
                escalation_reason="",
            )
            self.assertEqual(polished, "Refined Gemini response")

            adapter._client.models.should_fail = True
            fallback_reply = adapter.polish_response(
                customer=customer,
                language="en",
                sentiment=sentiment,
                action_summary=action_summary,
                rag_doc=None,
                should_escalate=False,
                escalation_reason="",
            )
            self.assertIn(customer["name"].split()[0], fallback_reply)
            self.assertIn(action_summary, fallback_reply)

    def test_validation_clamping_and_not_found_edge_cases(self) -> None:
        # 1. Non-object JSON payloads to /api/v1/chat -> 422 ErrorEnvelope
        for bad_payload in (["not", "an", "object"], "scalar-string"):
            resp = self.client.post("/api/v1/chat", json=bad_payload)
            self.assertEqual(resp.status_code, 422)
            body = resp.json()
            self.assertEqual(body["error"]["code"], "REQUEST_VALIDATION_ERROR")
            self.assertTrue(body["error"]["request_id"])
            self.assertEqual(body["error"]["request_id"], resp.headers["x-request-id"])

        # 2. Unknown entity 404s
        missing_cust = self.client.post(
            "/api/v1/chat",
            json={"customer_id": "CUST-DOES-NOT-EXIST", "message": "Hello"},
        )
        self.assertEqual(missing_cust.status_code, 404)
        self.assertEqual(missing_cust.json()["error"]["code"], "ENTITY_NOT_FOUND")

        missing_conv = self.client.post(
            "/api/v1/surveys",
            json={
                "conversation_id": "CONV-DOES-NOT-EXIST",
                "csat_score": 5,
                "resolved_confirmed": True,
            },
        )
        self.assertEqual(missing_conv.status_code, 404)
        self.assertEqual(missing_conv.json()["error"]["code"], "ENTITY_NOT_FOUND")

        missing_ho = self.client.post(
            "/api/v1/handoffs/HO-DOES-NOT-EXIST/reply",
            json={"reply_text": "Checking now"},
        )
        self.assertEqual(missing_ho.status_code, 404)
        self.assertEqual(missing_ho.json()["error"]["code"], "ENTITY_NOT_FOUND")

        # 3. Blank reply_text on an existing handoff -> 422
        esc = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-301",
                "message": "Someone made an unauthorized IMPS transfer of ₹2,50,000 from my account, I am calling my lawyer!",
            },
        )
        self.assertEqual(esc.status_code, 200)
        handoff_id = esc.json()["handoff"]["handoff_id"]

        blank_reply = self.client.post(
            f"/api/v1/handoffs/{handoff_id}/reply",
            json={"reply_text": "   "},
        )
        self.assertEqual(blank_reply.status_code, 422)
        self.assertEqual(blank_reply.json()["error"]["code"], "REQUEST_VALIDATION_ERROR")

        # 4. csat_score clamping (0->1, 10->5) & low-CSAT non-feedback branch
        chat1 = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-101",
                "message": "Where is my package? Order 1002 has not arrived yet.",
            },
        )
        self.assertEqual(chat1.status_code, 200)
        conv1 = chat1.json()["conversation_id"]

        srv1 = self.client.post(
            "/api/v1/surveys",
            json={
                "conversation_id": conv1,
                "csat_score": 0,
                "resolved_confirmed": False,
            },
        )
        self.assertEqual(srv1.status_code, 200)
        srv1_data = srv1.json()
        self.assertEqual(srv1_data["survey"]["csat_score"], 1)
        self.assertIsNone(srv1_data["feedback_recorded"])

        chat2 = self.client.post(
            "/api/v1/chat",
            json={
                "customer_id": "CUST-101",
                "message": "Where is my package? Order 1002 has not arrived yet.",
            },
        )
        self.assertEqual(chat2.status_code, 200)
        conv2 = chat2.json()["conversation_id"]

        srv2 = self.client.post(
            "/api/v1/surveys",
            json={
                "conversation_id": conv2,
                "csat_score": 10,
                "resolved_confirmed": True,
            },
        )
        self.assertEqual(srv2.status_code, 200)
        srv2_data = srv2.json()
        self.assertEqual(srv2_data["survey"]["csat_score"], 5)
        self.assertIsNotNone(srv2_data["feedback_recorded"])

        # 5. confidence_threshold clamping [0.30, 0.95]
        low_th = self.client.patch(
            "/api/v1/settings",
            json={"confidence_threshold": 0.10},
        )
        self.assertEqual(low_th.status_code, 200)
        self.assertEqual(low_th.json()["confidence_threshold"], 0.30)

        high_th = self.client.post(
            "/api/v1/settings/threshold",
            json={"confidence_threshold": 1.20},
        )
        self.assertEqual(high_th.status_code, 200)
        self.assertEqual(high_th.json()["confidence_threshold"], 0.95)


if __name__ == "__main__":
    unittest.main()
