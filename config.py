"""Application configuration for the Enterprise Customer Support Chatbot."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
ARTIFACTS_DIR = BASE_DIR / "artifacts"
MODELS_DIR = ARTIFACTS_DIR / "models"
DB_PATH = Path(os.getenv("SUPPORT_DB_PATH", str(ARTIFACTS_DIR / "support_chatbot.db")))


def _parse_csv_env(name: str, default: list[str]) -> list[str]:
    """Parse a comma-separated environment variable into stripped non-empty strings."""
    raw = os.getenv(name)
    if raw is None:
        return list(default)
    items = [item.strip() for item in raw.split(",") if item.strip()]
    return items if items else list(default)


@dataclass
class Settings:
    """Centralized runtime settings."""

    app_name: str = "ResolveAI Enterprise Support"
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "5050"))
    debug: bool = os.getenv("DEBUG", os.getenv("FLASK_DEBUG", "false")).lower() == "true"

    cors_origins: list[str] = field(
        default_factory=lambda: _parse_csv_env(
            "CORS_ORIGINS",
            [
                "http://127.0.0.1:5050",
                "http://localhost:5050",
                "http://localhost:3000",
            ],
        )
    )
    max_request_bytes: int = int(os.getenv("MAX_REQUEST_BYTES", "1048576"))
    serve_web_ui: bool = os.getenv("SERVE_WEB_UI", "true").lower() == "true"
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()

    # Security, API key authentication, demo endpoint gate, and rate limiting.
    api_key_pepper: str = os.getenv("API_KEY_PEPPER", "")
    bootstrap_admin_api_key: str = os.getenv("BOOTSTRAP_ADMIN_API_KEY", "")
    bootstrap_agent_api_key: str = os.getenv("BOOTSTRAP_AGENT_API_KEY", "")
    bootstrap_customer_api_key: str = os.getenv("BOOTSTRAP_CUSTOMER_API_KEY", "")
    bootstrap_customer_id: str = os.getenv("BOOTSTRAP_CUSTOMER_ID", "CUST-101")
    enable_demo_endpoints: bool = os.getenv("ENABLE_DEMO_ENDPOINTS", "false").lower() == "true"
    rate_limit_enabled: bool = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"
    rate_limit_window_seconds: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
    rate_limit_default_requests: int = int(os.getenv("RATE_LIMIT_DEFAULT_REQUESTS", "120"))
    rate_limit_chat_requests: int = int(os.getenv("RATE_LIMIT_CHAT_REQUESTS", "30"))
    rate_limit_retrain_requests: int = int(os.getenv("RATE_LIMIT_RETRAIN_REQUESTS", "5"))

    # Resolution confidence threshold below which the bot escalates to a human agent.
    confidence_threshold: float = float(os.getenv("CONFIDENCE_THRESHOLD", "0.65"))

    # Outbound webhook delivery & SSRF protection settings.
    allow_private_webhook_urls: bool = (
        os.getenv("ALLOW_PRIVATE_WEBHOOK_URLS", "false").lower() == "true"
    )
    webhook_timeout_seconds: float = float(os.getenv("WEBHOOK_TIMEOUT_SECONDS", "5.0"))
    webhook_max_attempts: int = max(1, int(os.getenv("WEBHOOK_MAX_ATTEMPTS", "3")))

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
