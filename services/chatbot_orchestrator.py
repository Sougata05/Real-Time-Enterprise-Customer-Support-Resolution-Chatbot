"""Central Real-Time Customer Support Orchestrator coordinating NLP, RAG, Sentiment, Confidence, Workflows, and Handoffs."""

from __future__ import annotations

import uuid
from typing import Any

from db.database import SupportDatabase
from ml.confidence import ResolutionConfidenceScorer
from ml.intent_model import IntentClassifier
from ml.language import LANGUAGE_NAMES, detect_language, localize
from ml.llm_adapter import ResponseAdapter
from ml.pii_guard import mask_pii
from ml.rag_engine import KnowledgeRetriever
from ml.sentiment import analyze_sentiment, summarize_sentiment_trajectory
from services.handoff_service import HandoffService
from services.workflow_engine import WorkflowEngine


class ChatbotOrchestrator:
    """Handles the complete real-time customer support lifecycle from first contact to resolution or handoff."""

    def __init__(
        self,
        db: SupportDatabase,
        intent_classifier: IntentClassifier | None = None,
        confidence_threshold: float | None = None,
    ) -> None:
        self.db = db
        self.intent_classifier = intent_classifier or IntentClassifier()
        self.rag = KnowledgeRetriever(
            docs=self.db.list_kb_docs(),
            workflows=self.db.get_workflows_map(),
        )
        self.scorer = ResolutionConfidenceScorer(
            threshold=confidence_threshold,
            workflow_lookup=self.db.get_workflow,
        )
        self.adapter = ResponseAdapter()
        self.workflows = WorkflowEngine(db)
        self.handoffs = HandoffService(db)

    def handle_message(
        self,
        *,
        customer_id: str,
        message_text: str,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        customer = self.db.get_customer(customer_id)
        if not customer:
            raise ValueError(f"Customer {customer_id} not found")

        conv = self.db.get_conversation(conversation_id) if conversation_id else None
        if conversation_id and conv is None:
            raise ValueError(f"Conversation {conversation_id} not found")
        if conv is not None and conv["customer_id"] != customer_id:
            raise PermissionError(
                f"Conversation {conversation_id} does not belong to customer {customer_id}"
            )
        detected_lang, lang_conf = detect_language(
            message_text,
            fallback=conv["detected_language"] if conv else customer.get("preferred_language", "en"),
        )
        # Keep conversation language on very short English/ambiguous ack replies if already non-English.
        if conv and len(message_text.strip().split()) <= 2 and lang_conf < 0.95:
            detected_lang = conv["detected_language"]

        pii_result = mask_pii(message_text)
        safe_text = pii_result.masked_text

        # Enrich short follow-ups in proactive threads with the proactive issue context
        classification_text = safe_text
        if conv and conv.get("is_proactive") and len(safe_text.split()) <= 4:
            proactive_intents = [
                m.get("intent", "")
                for m in conv.get("messages", [])
                if m.get("sender") == "bot" and str(m.get("intent", "")).startswith("proactive_")
            ]
            if proactive_intents:
                latest_pro = proactive_intents[-1]
                if latest_pro == "proactive_failed_payment":
                    classification_text = f"{safe_text} failed payment upi retry"
                elif latest_pro == "proactive_delayed_delivery":
                    classification_text = f"{safe_text} order tracking package delayed"
                elif latest_pro == "proactive_network_degradation":
                    classification_text = f"{safe_text} network signal tower down"

        sentiment = analyze_sentiment(safe_text)
        intent_result = self.intent_classifier.predict(classification_text)
        turn_count = (
            (sum(1 for m in conv["messages"] if m["sender"] == "customer") + 1)
            if conv
            else 1
        )

        # If already escalated to a live human agent, sync transcript directly without bot takeover.
        if conv is not None and conv["status"] == "escalated":
            conv_id = conv["conversation_id"]
            bot_reply = localize(detected_lang, "escalated_followup")
            with self.db.transaction():
                user_msg = self.db.add_message(
                    conversation_id=conv_id,
                    sender="customer",
                    text=safe_text,
                    language=detected_lang,
                    intent=intent_result["intent"],
                    confidence=intent_result["probability"],
                    sentiment_score=sentiment.sentiment_score,
                    anger_score=sentiment.anger_score,
                    tone_used=sentiment.recommended_tone,
                    metadata={
                        "normalized_text": intent_result["normalized_text"],
                        "pii_redactions": pii_result.redactions,
                    },
                )
                updated_conv = self.db.get_conversation(conv_id)
                assert updated_conv is not None
                messages = updated_conv["messages"]
                trajectory = summarize_sentiment_trajectory(messages)
                existing_ho = self.db.get_handoff_by_conversation(conv_id)
                if existing_ho:
                    transcript = [
                        {
                            "sender": m["sender"],
                            "text": m["text"],
                            "language": m["language"],
                            "sentiment_score": m["sentiment_score"],
                            "anger_score": m["anger_score"],
                            "created_at": m["created_at"],
                        }
                        for m in messages
                    ]
                    existing_ho = (
                        self.db.update_handoff(
                            existing_ho["handoff_id"], transcript=transcript
                        )
                        or existing_ho
                    )
                bot_msg = self.db.add_message(
                    conversation_id=conv_id,
                    sender="bot",
                    text=bot_reply,
                    language=detected_lang,
                    tone_used="reassuring_urgent",
                )
            return {
                "conversation_id": conv_id,
                "status": "escalated",
                "language": detected_lang,
                "language_name": LANGUAGE_NAMES.get(detected_lang, detected_lang),
                "intent": intent_result,
                "sentiment": sentiment.to_dict(),
                "sentiment_trajectory": trajectory,
                "confidence": {
                    "score": updated_conv["current_confidence"],
                    "threshold": self.scorer.threshold,
                    "should_escalate": True,
                },
                "user_message": user_msg,
                "bot_message": bot_msg,
                "handoff": existing_ho,
                "pii_redactions": pii_result.redactions,
                "trigger_survey": False,
                "backend": self.adapter.active_backend,
            }

        conv_id = conv["conversation_id"] if conv else f"CONV-{uuid.uuid4().hex[:8].upper()}"

        # Retrieve product docs & workflows
        rag_docs = self.rag.retrieve(
            query=classification_text,
            predicted_intent=intent_result["intent"],
            industry=customer["industry"],
            top_k=2,
        )

        # Score resolution confidence
        assessment = self.scorer.score(
            user_text=safe_text,
            intent_result=intent_result,
            rag_docs=rag_docs,
            sentiment=sentiment,
            customer=customer,
            turn_count=turn_count,
        )

        escalate_reply_text: str | None = None
        if assessment.should_escalate:
            escalate_reply_text = self.adapter.polish_response(
                customer=customer,
                language=detected_lang,
                sentiment=sentiment,
                action_summary="",
                rag_doc=rag_docs[0] if rag_docs else None,
                should_escalate=True,
                escalation_reason=assessment.escalation_reason,
            )

        handoff = None
        workflow_result = None
        trigger_survey = False

        with self.db.transaction():
            if conv is None:
                self.db.create_conversation(
                    customer_id=customer_id,
                    industry=customer["industry"],
                    detected_language=detected_lang,
                    conversation_id=conv_id,
                )

            # Save incoming customer message (PII-redacted)
            user_msg = self.db.add_message(
                conversation_id=conv_id,
                sender="customer",
                text=safe_text,
                language=detected_lang,
                intent=intent_result["intent"],
                confidence=intent_result["probability"],
                sentiment_score=sentiment.sentiment_score,
                anger_score=sentiment.anger_score,
                tone_used=sentiment.recommended_tone,
                metadata={
                    "normalized_text": intent_result["normalized_text"],
                    "pii_redactions": pii_result.redactions,
                },
            )

            updated_conv = self.db.get_conversation(conv_id)
            assert updated_conv is not None
            messages = updated_conv["messages"]
            trajectory = summarize_sentiment_trajectory(messages)

            self.db.update_conversation_state(
                conv_id,
                detected_language=detected_lang,
                current_intent=intent_result["intent"],
                current_confidence=assessment.score,
                avg_sentiment=trajectory["avg_sentiment"],
            )

            if assessment.should_escalate:
                assert escalate_reply_text is not None
                bot_msg = self.db.add_message(
                    conversation_id=conv_id,
                    sender="bot",
                    text=escalate_reply_text,
                    language=detected_lang,
                    intent=intent_result["intent"],
                    confidence=assessment.score,
                    sentiment_score=sentiment.sentiment_score,
                    anger_score=sentiment.anger_score,
                    tone_used=sentiment.recommended_tone,
                    metadata={"escalated": True, "reason": assessment.escalation_reason},
                )
                handoff = self.handoffs.escalate_conversation(
                    conversation_id=conv_id,
                    customer=customer,
                    intent=intent_result["intent"],
                    assessment=assessment,
                    rag_docs=rag_docs,
                    language=detected_lang,
                )
                final_status = "escalated"
            else:
                workflow_result = self.workflows.execute(
                    intent=intent_result["intent"],
                    customer=customer,
                    language=detected_lang,
                    user_text=safe_text,
                    conversation_id=conv_id,
                )
                reply_text = self.adapter.polish_response(
                    customer=customer,
                    language=detected_lang,
                    sentiment=sentiment,
                    action_summary=workflow_result["summary"],
                    rag_doc=rag_docs[0] if rag_docs else None,
                    should_escalate=False,
                    escalation_reason="",
                )
                bot_msg = self.db.add_message(
                    conversation_id=conv_id,
                    sender="bot",
                    text=reply_text,
                    language=detected_lang,
                    intent=intent_result["intent"],
                    confidence=assessment.score,
                    sentiment_score=sentiment.sentiment_score,
                    anger_score=sentiment.anger_score,
                    tone_used=sentiment.recommended_tone,
                    metadata={
                        "workflow_action": workflow_result["action_taken"],
                        "record_id": workflow_result["record_id"],
                        "doc_id": rag_docs[0]["doc_id"] if rag_docs else "",
                    },
                )
                if workflow_result["resolved"]:
                    self.db.update_conversation_state(conv_id, status="resolved_auto")
                    final_status = "resolved_auto"
                    trigger_survey = True
                    survey_text = localize(detected_lang, "survey_prompt")
                    self.db.add_message(
                        conversation_id=conv_id,
                        sender="bot",
                        text=survey_text,
                        language=detected_lang,
                        tone_used="survey_request",
                        metadata={"trigger_survey": True},
                    )
                else:
                    final_status = "active"

        return {
            "conversation_id": conv_id,
            "status": final_status,
            "language": detected_lang,
            "language_name": LANGUAGE_NAMES.get(detected_lang, detected_lang),
            "intent": intent_result,
            "sentiment": sentiment.to_dict(),
            "sentiment_trajectory": trajectory,
            "confidence": assessment.to_dict(),
            "rag_docs": rag_docs,
            "workflow_result": workflow_result,
            "user_message": user_msg,
            "bot_message": bot_msg,
            "handoff": handoff,
            "pii_redactions": pii_result.redactions,
            "trigger_survey": trigger_survey,
            "backend": self.adapter.active_backend,
        }
