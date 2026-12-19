"""Background job orchestration service for asynchronous model retraining."""

from __future__ import annotations

import logging
import threading
from typing import Any

from db.database import SupportDatabase, utc_now
from services.event_bus import EventBus
from services.survey_feedback import SurveyFeedbackService

logger = logging.getLogger("resolveai.api")


class JobService:
    """Queues and executes serialized background jobs with SQLite status persistence."""

    def __init__(
        self,
        db: SupportDatabase,
        survey_service: SurveyFeedbackService,
        event_bus: EventBus,
    ) -> None:
        self.db = db
        self.survey_service = survey_service
        self.event_bus = event_bus
        self._lock = threading.Lock()

    def enqueue_retrain_job(
        self, *, created_by_key_id: str | None = None
    ) -> dict[str, Any]:
        """Persist a new queued model_retrain job record."""
        return self.db.create_job(
            job_type="model_retrain",
            created_by_key_id=created_by_key_id,
        )

    def run_retrain_job(self, job_id: str) -> dict[str, Any] | None:
        """Execute a queued retrain job under lock and publish completion/failure SSE events."""
        with self._lock:
            job = self.db.get_job(job_id)
            if job is None:
                return None

            self.db.update_job(job_id, status="running", started_at=utc_now())
            try:
                result = self.survey_service.retrain_from_feedback()
                updated = self.db.update_job(
                    job_id,
                    status="succeeded",
                    result=result,
                    error_message="",
                    completed_at=utc_now(),
                )
                self.event_bus.publish(
                    "model_retrained",
                    {
                        "job_id": job_id,
                        "status": "succeeded",
                        "newly_incorporated": result["newly_incorporated"],
                        "model_stats": result["model_stats"],
                    },
                )
                return updated
            except Exception as exc:
                logger.exception("Background retrain job %s failed", job_id)
                updated = self.db.update_job(
                    job_id,
                    status="failed",
                    error_message=str(exc),
                    completed_at=utc_now(),
                )
                self.event_bus.publish(
                    "model_retrain_failed",
                    {
                        "job_id": job_id,
                        "status": "failed",
                        "error_message": str(exc),
                    },
                )
                return updated
