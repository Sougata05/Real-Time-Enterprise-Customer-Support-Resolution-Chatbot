"""Live Agent Handoff Module transferring full context so customers never repeat themselves."""

from __future__ import annotations

from typing import Any

from db.database import DatabaseConflictError, SupportDatabase
from ml.confidence import ConfidenceAssessment
from ml.language import LANGUAGE_NAMES, localize
from ml.pii_guard import mask_pii
from ml.sentiment import summarize_sentiment_trajectory


class HandoffService:
    """Packages complete conversation & customer context and manages live human agent handoffs."""

    def __init__(self, db: SupportDatabase) -> None:
        self.db = db

    def escalate_conversation(
        self,
        *,
        conversation_id: str,
        customer: dict[str, Any],
        intent: str,
        assessment: ConfidenceAssessment,
        rag_docs: list[dict[str, Any]],
        language: str,
    ) -> dict[str, Any]:
        with self.db.transaction():
            # Avoid duplicate pending handoffs for the same conversation.
            existing = self.db.get_handoff_by_conversation(conversation_id)
            if existing and existing["status"] in ("pending", "claimed"):
                return existing

            conv = self.db.get_conversation(conversation_id)
            messages = conv["messages"] if conv else []
            sentiment_summary = summarize_sentiment_trajectory(messages)

            wf = self.db.get_workflow(intent) or {}
            wf_steps = " -> ".join(wf.get("steps", ["Review customer context", "Resolve issue directly"]))
            doc_summary = rag_docs[0]["content"] if rag_docs else "Follow standard specialist escalation SOP."
            suggested_resolution = (
                f"Classification: {intent} | Policy: {doc_summary} | "
                f"Recommended Workflow ({wf.get('workflow_id', 'SOP-ESC')}): {wf_steps}"
            )

            first_name = customer["name"].split()[0]
            lang_label = LANGUAGE_NAMES.get(language, language)
            draft_reply = (
                f"Hi {first_name}, I'm a senior specialist taking over your case right now. "
                f"I've reviewed your full chat history and your {customer['tier']} profile—you don't need to repeat anything. "
                f"Let's resolve your {intent.replace('_', ' ')} immediately."
            )

            priority = "critical" if (
                intent == "fraud_unauthorized_wire" or sentiment_summary["peak_anger"] >= 0.75
            ) else "high"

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

            handoff = self.db.create_handoff(
                {
                    "conversation_id": conversation_id,
                    "customer_id": customer["customer_id"],
                    "priority": priority,
                    "issue_classification": f"{intent} ({lang_label})",
                    "confidence_score": assessment.score,
                    "confidence_breakdown": assessment.breakdown,
                    "sentiment_summary": sentiment_summary,
                    "customer_profile": customer,
                    "transcript": transcript,
                    "suggested_resolution": suggested_resolution,
                    "draft_agent_reply": draft_reply,
                }
            )

            self.db.update_conversation_state(
                conversation_id,
                status="escalated",
                escalation_reason=assessment.escalation_reason,
            )
            return handoff

    def claim_handoff(self, handoff_id: str, agent_name: str) -> dict[str, Any] | None:
        with self.db.transaction():
            handoff = self.db.get_handoff(handoff_id)
            if not handoff:
                return None
            if handoff["status"] == "resolved":
                raise DatabaseConflictError(
                    f"Handoff {handoff_id} is already resolved and cannot be claimed"
                )
            return self.db.update_handoff(
                handoff_id,
                status="claimed",
                assigned_agent=agent_name,
            )

    def send_agent_reply(
        self,
        handoff_id: str,
        agent_name: str,
        reply_text: str,
        resolve_ticket: bool = False,
        resolution_notes: str = "",
    ) -> dict[str, Any] | None:
        with self.db.transaction():
            handoff = self.db.get_handoff(handoff_id)
            if not handoff:
                return None
            if handoff["status"] == "resolved":
                raise DatabaseConflictError(
                    f"Handoff {handoff_id} is already resolved and cannot receive replies"
                )

            conv_id = handoff["conversation_id"]
            conv = self.db.get_conversation(conv_id)
            lang = conv["detected_language"] if conv else "en"

            reply_pii = mask_pii(reply_text)
            safe_notes = mask_pii(resolution_notes).masked_text if resolution_notes else ""
            msg_metadata: dict[str, Any] = {"agent_name": agent_name}
            if reply_pii.redactions:
                msg_metadata["pii_redactions"] = reply_pii.redactions

            self.db.add_message(
                conversation_id=conv_id,
                sender="human_agent",
                text=reply_pii.masked_text,
                language=lang,
                tone_used="human_specialist",
                metadata=msg_metadata,
            )

            if resolve_ticket:
                survey_msg = localize(lang, "survey_prompt")
                self.db.add_message(
                    conversation_id=conv_id,
                    sender="bot",
                    text=survey_msg,
                    language=lang,
                    tone_used="survey_request",
                    metadata={"trigger_survey": True},
                )
                self.db.update_conversation_state(conv_id, status="agent_resolved")
                new_status = "resolved"
            else:
                new_status = "claimed"

            updated_conv = self.db.get_conversation(conv_id)
            transcript = [
                {
                    "sender": m["sender"],
                    "text": m["text"],
                    "language": m["language"],
                    "sentiment_score": m["sentiment_score"],
                    "anger_score": m["anger_score"],
                    "created_at": m["created_at"],
                }
                for m in (updated_conv["messages"] if updated_conv else [])
            ]

            return self.db.update_handoff(
                handoff_id,
                status=new_status,
                assigned_agent=agent_name,
                resolution_notes=safe_notes or handoff["resolution_notes"],
                transcript=transcript,
            )
