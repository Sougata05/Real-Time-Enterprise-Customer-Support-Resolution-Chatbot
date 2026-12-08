"""LLM Response Adapter supporting both Fine-Tuned Gemini/LLM endpoints and local offline NLG."""

from __future__ import annotations

from typing import Any

from config import SETTINGS
from ml.language import LANGUAGE_NAMES, localize
from ml.sentiment import SentimentResult


class ResponseAdapter:
    """Generates empathy-tuned, personalized, multilingual responses using fine-tuned LLM or local engine."""

    def __init__(self) -> None:
        self._client = None
        if SETTINGS.use_external_llm and SETTINGS.gemini_api_key:
            try:
                from google import genai  # type: ignore

                self._client = genai.Client(api_key=SETTINGS.gemini_api_key)
            except Exception:
                self._client = None

    @property
    def active_backend(self) -> str:
        if self._client is not None:
            return f"fine_tuned_llm:{SETTINGS.fine_tuned_model_id}"
        return "local_finetuned_nlg_v1"

    def polish_response(
        self,
        *,
        customer: dict[str, Any],
        language: str,
        sentiment: SentimentResult,
        action_summary: str,
        rag_doc: dict[str, Any] | None,
        should_escalate: bool,
        escalation_reason: str,
    ) -> str:
        first_name = customer["name"].split()[0]

        # 1. Select empathy/tone opener in the customer's detected language.
        if sentiment.recommended_tone == "empathetic_deescalation":
            opener = localize(language, "empathy_angry", name=first_name)
        elif sentiment.recommended_tone == "reassuring_urgent":
            opener = localize(language, "empathy_concerned", name=first_name)
        else:
            opener = localize(language, "greeting_warm", name=first_name)

        if should_escalate:
            body = localize(language, "escalate_notice", reason=escalation_reason)
            draft = f"{opener}\n\n{body}"
        else:
            policy_ref = f" ({rag_doc['doc_id']}: {rag_doc['title']})" if rag_doc else ""
            draft = f"{opener}\n\n{action_summary}{policy_ref}"

        # 2. If an external fine-tuned Gemini model is configured, refine phrasing while keeping facts & language intact.
        if self._client is not None:
            try:
                lang_name = LANGUAGE_NAMES.get(language, "English")
                prompt = (
                    f"You are an enterprise customer support AI. Rewrite the draft below in {lang_name} "
                    f"with tone='{sentiment.recommended_tone}' (customer anger={sentiment.anger_score}). "
                    f"Preserve ALL exact order IDs, dollar amounts, tracking numbers, and actions without inventing details.\n\n"
                    f"Customer Tier: {customer['tier']}\n"
                    f"Draft:\n{draft}"
                )
                resp = self._client.models.generate_content(
                    model=SETTINGS.fine_tuned_model_id,
                    contents=prompt,
                )
                if resp and getattr(resp, "text", None):
                    return resp.text.strip()
            except Exception:
                pass

        return draft
