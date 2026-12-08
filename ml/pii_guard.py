"""PII Guardrail module that redacts Aadhaar, PAN, card numbers, OTPs, and CVVs before logging or LLM calls."""

from __future__ import annotations

import re
from dataclasses import dataclass

# 16-digit card number (with optional spaces or hyphens, preserving last 4 digits)
_CARD_RE = re.compile(r"\b(?:\d{4}[-\s]?){3}(\d{4})\b")

# 12-digit Aadhaar number (grouped 4-4-4 or 12 consecutive digits, avoiding currency/amounts)
_AADHAAR_GROUPED_RE = re.compile(r"\b\d{4}[-\s]\d{4}[-\s]\d{4}\b")
_AADHAAR_PLAIN_RE = re.compile(r"(?<![₹,\d])\b\d{12}\b(?![,\d])")

# Indian PAN card format: 5 letters + 4 digits + 1 letter
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)

# OTP / CVV / PIN mentions
_OTP_RE = re.compile(r"\b(otp|one[-\s]?time\s+password)\s*(?:is|:|=|-)?\s*(\d{4,8})\b", re.IGNORECASE)
_SECRET_PIN_RE = re.compile(r"\b(cvv|cvc|upi\s*pin|atm\s*pin|mpin)\s*(?:is|:|=|-)?\s*(\d{3,6})\b", re.IGNORECASE)


@dataclass
class PIIMaskResult:
    masked_text: str
    redactions: list[str]

    @property
    def has_pii(self) -> bool:
        return len(self.redactions) > 0


def mask_pii(text: str) -> PIIMaskResult:
    """Redact sensitive Indian & financial PII while keeping last-4 card digits for support context."""
    if not text:
        return PIIMaskResult(masked_text=text, redactions=[])

    redactions: list[str] = []
    masked = text

    if _CARD_RE.search(masked):
        masked = _CARD_RE.sub(lambda m: f"XXXX-XXXX-XXXX-{m.group(1)}", masked)
        redactions.append("CARD_NUMBER")

    if _AADHAAR_GROUPED_RE.search(masked) or _AADHAAR_PLAIN_RE.search(masked):
        masked = _AADHAAR_GROUPED_RE.sub("[AADHAAR-REDACTED]", masked)
        masked = _AADHAAR_PLAIN_RE.sub("[AADHAAR-REDACTED]", masked)
        redactions.append("AADHAAR")

    if _PAN_RE.search(masked):
        masked = _PAN_RE.sub("[PAN-REDACTED]", masked)
        redactions.append("PAN")

    if _OTP_RE.search(masked):
        masked = _OTP_RE.sub(lambda m: f"{m.group(1)} [OTP-REDACTED]", masked)
        redactions.append("OTP")

    if _SECRET_PIN_RE.search(masked):
        masked = _SECRET_PIN_RE.sub(lambda m: f"{m.group(1)} [SECRET-REDACTED]", masked)
        redactions.append("PIN/CVV")

    return PIIMaskResult(masked_text=masked, redactions=redactions)
