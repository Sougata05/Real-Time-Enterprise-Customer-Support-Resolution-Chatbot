"""Application configuration for the Enterprise Customer Support Chatbot."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
ARTIFACTS_DIR = BASE_DIR / "artifacts"
MODELS_DIR = ARTIFACTS_DIR / "models"
DB_PATH = Path(os.getenv("SUPPORT_DB_PATH", str(ARTIFACTS_DIR / "support_chatbot.db")))


@dataclass
class Settings:
    """Centralized runtime settings."""

    app_name: str = "ResolveAI Enterprise Support"
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "5050"))
    debug: bool = os.getenv("FLASK_DEBUG", "false").lower() == "true"

    # Resolution confidence threshold below which the bot escalates to a human agent.
    confidence_threshold: float = float(os.getenv("CONFIDENCE_THRESHOLD", "0.65"))

    # Optional external LLM / Fine-Tuned Gemini configuration.
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    fine_tuned_model_id: str = os.getenv("FINE_TUNED_MODEL_ID", "gemini-2.5-flash")
    use_external_llm: bool = os.getenv("USE_EXTERNAL_LLM", "false").lower() == "true"

    # Currency settings (Indian Rupee by default).
    currency_symbol: str = os.getenv("CURRENCY_SYMBOL", "₹")
    currency_code: str = os.getenv("CURRENCY_CODE", "INR")

    # Supported industries / verticals (Indian Enterprise Profiles).
    industries: dict[str, dict[str, str]] = field(
        default_factory=lambda: {
            "ecommerce": {
                "brand": "BharatKart Commerce",
                "domain_label": "E-Commerce & Retail (India)",
                "sla_minutes": "15",
            },
            "telecom": {
                "brand": "BharatTel 5G",
                "domain_label": "Telecom & Connectivity (India)",
                "sla_minutes": "10",
            },
            "banking": {
                "brand": "IndiShield Bank & Insurance",
                "domain_label": "Banking, UPI & Insurance (India)",
                "sla_minutes": "5",
            },
        }
    )

    supported_languages: tuple[str, ...] = ("en", "es", "fr", "de", "hi", "bn", "pt")


SETTINGS = Settings()
MODELS_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)
ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
