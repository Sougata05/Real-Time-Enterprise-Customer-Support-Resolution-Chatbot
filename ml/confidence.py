"""Multi-signal Resolution Confidence Scorer with explainable escalation decisions."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from config import SETTINGS
from data.seed_data import RESOLUTION_WORKFLOWS
from ml.sentiment import SentimentResult


@dataclass
class ConfidenceAssessment:
    score: float
    threshold: float
    should_escalate: bool
    escalation_reason: str
    breakdown: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "threshold": self.threshold,
            "should_escalate": self.should_escalate,
            "escalation_reason": self.escalation_reason,
            "breakdown": self.breakdown,
        }


class ResolutionConfidenceScorer:
    """Computes calibrated resolution confidence and triggers human handoff below threshold."""

    def __init__(
        self,
        threshold: float | None = None,
        workflow_lookup: Callable[[str], dict[str, Any] | None] | None = None,
    ) -> None:
        self.threshold = threshold if threshold is not None else SETTINGS.confidence_threshold
        self._workflow_lookup = workflow_lookup or (
            lambda intent: RESOLUTION_WORKFLOWS.get(intent)
        )

    def score(
        self,
        *,
        user_text: str,
        intent_result: dict[str, Any],
        rag_docs: list[dict[str, Any]],
        sentiment: SentimentResult,
        customer: dict[str, Any],
        turn_count: int = 1,
    ) -> ConfidenceAssessment:
        intent = intent_result["intent"]
        raw_prob = float(intent_result["probability"])
        candidates = intent_result.get("top_candidates", [])
        second_prob = float(candidates[1]["probability"]) if len(candidates) > 1 else 0.0
        margin = max(0.0, raw_prob - second_prob)

        # Normalize multi-class probability + top-2 margin into a 0..1 intent certainty score.
        intent_certainty = min(1.0, round(0.45 * raw_prob + 0.75 * margin + 0.22, 3))
        if raw_prob < 0.22:
            intent_certainty = min(intent_certainty, 0.35)

        rag_score = float(rag_docs[0]["similarity"]) if rag_docs else 0.0
        workflow = self._workflow_lookup(intent) or {}
        autonomous_eligible = bool(workflow.get("autonomous_eligible", False))
        risk_level = workflow.get("risk_level", "high")

        # Check if customer has relevant records for grounded execution.
        has_records = bool(customer.get("records"))
        context_grounding = 0.90 if has_records else 0.55

        # Detect explicit human / legal / high-value triggers in text.
        lowered = user_text.lower()
        explicit_human = any(
            phrase in lowered
            for phrase in (
                "human", "real person", "supervisor", "manager", "representative",
                "lawyer", "attorney", "sue", "regulator", "ombudsman", "consumer forum",
                "agente humano", "conseiller",
            )
        )
        amounts = [
            float(m.replace(",", ""))
            for m in re.findall(r"(?:₹|rs\.?|inr|\$)?\s*\b(\d{1,3}(?:,\d{2,3})+|\d{5,})\b", lowered)
        ]
        high_value_dispute = any(amt >= 50000 for amt in amounts) or any(
            word in lowered for word in ("lakh", "crore")
        )

        # Weighted base confidence
        base_score = (
            0.46 * intent_certainty
            + 0.24 * min(1.0, rag_score)
            + 0.20 * context_grounding
            + 0.10 * (1.0 if autonomous_eligible else 0.0)
        )

        # Penalties for risk, anger, or repeated unresolved turns
        penalty = 0.0
        reasons: list[str] = []

        if not autonomous_eligible or risk_level == "critical":
            penalty += 0.55
            reasons.append(f"High-risk/mandatory escalation workflow ({intent})")
        if explicit_human:
            penalty += 0.50
            reasons.append("Customer explicitly requested human/legal escalation")
        if high_value_dispute:
            penalty += 0.35
            reasons.append("High-value transaction dispute (>= ₹50,000)")
        if sentiment.anger_score >= 0.80 and turn_count >= 2:
            penalty += 0.28
            reasons.append("Sustained severe customer anger")
        elif sentiment.anger_score >= 0.75:
            penalty += 0.10
        if raw_prob < 0.22:
            penalty += 0.20
            reasons.append("Ambiguous customer intent")

        final_score = max(0.05, min(0.99, round(base_score - penalty, 3)))
        should_escalate = final_score < self.threshold

        if should_escalate and not reasons:
            reasons.append(
                f"Resolution confidence ({final_score:.2f}) fell below threshold ({self.threshold:.2f})"
            )

        return ConfidenceAssessment(
            score=final_score,
            threshold=self.threshold,
            should_escalate=should_escalate,
            escalation_reason="; ".join(reasons) if should_escalate else "",
            breakdown={
                "raw_intent_probability": raw_prob,
                "intent_certainty": intent_certainty,
                "top2_margin": round(margin, 3),
                "rag_similarity": round(rag_score, 3),
                "context_grounding": context_grounding,
                "autonomous_eligible": autonomous_eligible,
                "risk_level": risk_level,
                "anger_score": sentiment.anger_score,
                "penalty_applied": round(penalty, 3),
            },
        )
