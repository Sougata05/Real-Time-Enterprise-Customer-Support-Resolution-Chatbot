"""Real-time sentiment analysis, anger detection, tone adaptation, and trajectory tracking."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Weighted lexicons covering English & common multilingual sentiment markers.
NEGATIVE_WORDS: dict[str, float] = {
    "wtf": -0.85,
    "terrible": -0.8,
    "horrible": -0.8,
    "worst": -0.8,
    "useless": -0.8,
    "scam": -0.9,
    "stolen": -0.85,
    "fraud": -0.85,
    "sue": -0.9,
    "lawyer": -0.85,
    "attorney": -0.85,
    "angry": -0.75,
    "furious": -0.85,
    "unacceptable": -0.8,
    "ridiculous": -0.7,
    "broken": -0.5,
    "brokn": -0.5,
    "smashed": -0.6,
    "damaged": -0.5,
    "late": -0.4,
    "delay": -0.4,
    "delayed": -0.4,
    "missing": -0.5,
    "failed": -0.45,
    "faild": -0.45,
    "declined": -0.45,
    "declind": -0.45,
    "twice": -0.4,
    "charged": -0.2,
    "chargd": -0.25,
    "problem": -0.35,
    "issue": -0.25,
    "lost": -0.45,
    "slow": -0.4,
    "down": -0.35,
    "hate": -0.75,
    "frustrated": -0.65,
    "annoyed": -0.55,
    "waitin": -0.4,
    "waiting": -0.35,
    "never": -0.4,
    "no": -0.15,
    "not": -0.15,
    "fix": -0.2,
    "asap": -0.35,
    "urgent": -0.45,
    "robo": -0.8,
    "cobraron": -0.4,
    "retrasado": -0.4,
    "atrasado": -0.4,
    "echoue": -0.45,
    "casse": -0.5,
    "नाराज़": -0.7,
    "टूटा": -0.5,
    "विफल": -0.45,
    "ভাঙা": -0.5,
    "নষ্ট": -0.55,
    "দেরি": -0.4,
    "বিফল": -0.45,
    "বিরক্ত": -0.65,
    "রাগ": -0.75,
    "প্রতারণা": -0.85,
    "চুরি": -0.85,
}

POSITIVE_WORDS: dict[str, float] = {
    "thanks": 0.65,
    "thank": 0.65,
    "awesome": 0.8,
    "great": 0.7,
    "good": 0.5,
    "helpful": 0.7,
    "perfect": 0.8,
    "love": 0.75,
    "appreciate": 0.75,
    "happy": 0.7,
    "resolved": 0.6,
    "worked": 0.6,
    "gracias": 0.7,
    "merci": 0.7,
    "danke": 0.7,
    "obrigado": 0.7,
    "धन्यवाद": 0.7,
    "ধন্যবাদ": 0.75,
    "ভালো": 0.6,
    "সাহায্য": 0.25,
    "সমাধান": 0.6,
    "please": 0.15,
    "pls": 0.1,
}

ANGER_TRIGGERS = {
    "wtf", "useless", "scam", "sue", "lawyer", "attorney", "furious",
    "ridiculous", "unacceptable", "worst", "terrible", "horrible",
    "supervisor", "manager", "regulator", "bureau", "hate", "stolen",
}


@dataclass
class SentimentResult:
    sentiment_score: float  # -1.0 (very negative) to +1.0 (very positive)
    anger_score: float      # 0.0 to 1.0
    urgency_score: float    # 0.0 to 1.0
    label: str              # angry | frustrated | neutral | positive
    recommended_tone: str   # empathetic_deescalation | reassuring_urgent | professional_helpful | warm_appreciative

    def to_dict(self) -> dict[str, Any]:
        return {
            "sentiment_score": self.sentiment_score,
            "anger_score": self.anger_score,
            "urgency_score": self.urgency_score,
            "label": self.label,
            "recommended_tone": self.recommended_tone,
        }


def analyze_sentiment(text: str) -> SentimentResult:
    """Compute real-time sentiment, anger, urgency, and response tone recommendation."""
    if not text.strip():
        return SentimentResult(0.0, 0.0, 0.0, "neutral", "professional_helpful")

    tokens = re.findall(r"[\w\u0900-\u097F\u0980-\u09FF]+", text.lower())
    raw_score = 0.0
    hits = 0
    anger_hits = 0

    for tok in tokens:
        if tok in NEGATIVE_WORDS:
            raw_score += NEGATIVE_WORDS[tok]
            hits += 1
        elif tok in POSITIVE_WORDS:
            raw_score += POSITIVE_WORDS[tok]
            hits += 1
        if tok in ANGER_TRIGGERS:
            anger_hits += 1

    # Structural signals: ALL CAPS ratio & exclamation marks boost anger/urgency
    alpha_chars = [c for c in text if c.isalpha()]
    caps_ratio = (sum(1 for c in alpha_chars if c.isupper()) / len(alpha_chars)) if alpha_chars else 0.0
    excl_count = text.count("!")

    if caps_ratio > 0.45 and len(alpha_chars) >= 6:
        raw_score -= 0.35
        anger_hits += 1
    if excl_count >= 2:
        raw_score -= 0.2

    normalized = max(-1.0, min(1.0, raw_score / max(1.0, hits ** 0.5)))

    anger_score = min(
        1.0,
        max(
            0.0,
            (0.32 * anger_hits)
            + (0.25 if caps_ratio > 0.45 else 0.0)
            + (0.15 if excl_count >= 2 else 0.0)
            + (max(0.0, -normalized) * 0.45),
        ),
    )

    urgency_keywords = {"asap", "urgent", "now", "immediately", "fast", "right now", "ahora"}
    urgency_hits = sum(1 for kw in urgency_keywords if kw in text.lower())
    urgency_score = min(1.0, round(0.25 * urgency_hits + 0.45 * anger_score, 2))

    if anger_score >= 0.55 or normalized <= -0.55:
        label = "angry"
        tone = "empathetic_deescalation"
    elif normalized <= -0.15 or urgency_score >= 0.45:
        label = "frustrated"
        tone = "reassuring_urgent"
    elif normalized >= 0.35:
        label = "positive"
        tone = "warm_appreciative"
    else:
        label = "neutral"
        tone = "professional_helpful"

    return SentimentResult(
        sentiment_score=round(normalized, 2),
        anger_score=round(anger_score, 2),
        urgency_score=round(urgency_score, 2),
        label=label,
        recommended_tone=tone,
    )


def summarize_sentiment_trajectory(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Track customer sentiment over the conversation and detect improving/deteriorating trend."""
    user_msgs = [m for m in messages if m.get("sender") == "customer"]
    if not user_msgs:
        return {
            "scores": [],
            "latest_sentiment": 0.0,
            "avg_sentiment": 0.0,
            "peak_anger": 0.0,
            "trajectory": "stable",
        }

    scores = [float(m.get("sentiment_score", 0.0)) for m in user_msgs]
    angers = [float(m.get("anger_score", 0.0)) for m in user_msgs]
    avg_s = round(sum(scores) / len(scores), 2)
    peak_anger = round(max(angers), 2)

    trajectory = "stable"
    if len(scores) >= 2:
        delta = scores[-1] - scores[0]
        if delta >= 0.25:
            trajectory = "improving"
        elif delta <= -0.25:
            trajectory = "deteriorating"

    return {
        "scores": scores,
        "latest_sentiment": scores[-1],
        "avg_sentiment": avg_s,
        "peak_anger": peak_anger,
        "trajectory": trajectory,
    }
