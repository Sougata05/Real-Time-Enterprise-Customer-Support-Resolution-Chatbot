"""Post-interaction satisfaction survey handler and closed-loop model improvement pipeline."""

from __future__ import annotations

from typing import Any

from db.database import SupportDatabase
from ml.intent_model import IntentClassifier
from ml.pii_guard import mask_pii


class SurveyFeedbackService:
    """Collects CSAT surveys and feeds labeled resolution outcomes back into model retraining."""

    def __init__(self, db: SupportDatabase, intent_classifier: IntentClassifier) -> None:
        self.db = db
        self.intent_classifier = intent_classifier

    def submit_survey(
        self,
        *,
        conversation_id: str,
        csat_score: int,
        resolved_confirmed: bool,
        comment: str = "",
        corrected_intent: str | None = None,
    ) -> dict[str, Any]:
        with self.db.transaction():
            conv = self.db.get_conversation(conversation_id)
            if not conv:
                raise ValueError(f"Conversation {conversation_id} not found")

            csat_clamped = max(1, min(5, int(csat_score)))
            safe_comment = mask_pii(comment).masked_text if comment else ""
            survey = self.db.save_survey(
                conversation_id=conversation_id,
                customer_id=conv["customer_id"],
                csat_score=csat_clamped,
                resolved_confirmed=resolved_confirmed,
                comment=safe_comment,
            )

            # Extract the customer's first complaint message as a training sample for continuous improvement.
            customer_msgs = [m for m in conv["messages"] if m["sender"] == "customer"]
            feedback_entry = None
            if customer_msgs:
                first_msg = customer_msgs[0]
                predicted_intent = first_msg.get("intent") or conv.get("current_intent") or "general"
                target_intent = corrected_intent.strip() if corrected_intent else predicted_intent

                # Record feedback when CSAT is strong (>=4 & confirmed) or when an agent/user provides a corrected intent.
                if (csat_clamped >= 4 and resolved_confirmed) or corrected_intent:
                    safe_user_text = mask_pii(first_msg["text"]).masked_text
                    feedback_entry = self.db.add_feedback_record(
                        conversation_id=conversation_id,
                        user_text=safe_user_text,
                        predicted_intent=predicted_intent,
                        corrected_intent=target_intent,
                        csat_score=csat_clamped,
                    )

            return {
                "survey": survey,
                "feedback_recorded": feedback_entry,
            }

    def retrain_from_feedback(self) -> dict[str, Any]:
        """Incorporate all recorded feedback samples and retrain the local intent model."""
        all_feedback = self.db.list_feedback_records(unused_only=False)
        pending_ids = [
            f["feedback_id"] for f in all_feedback if not f["used_in_training"]
        ]
        stats = self.intent_classifier.train(extra_feedback=all_feedback)
        self.db.mark_feedback_trained(pending_ids)
        return {
            "newly_incorporated": len(pending_ids),
            "model_stats": stats,
        }
