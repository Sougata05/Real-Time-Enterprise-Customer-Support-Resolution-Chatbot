"""Flask web application & REST APIs for the Real-Time Enterprise Customer Support Chatbot."""

from __future__ import annotations

from flask import Flask, Response, jsonify, render_template, request, stream_with_context

from config import SETTINGS
from db.database import SupportDatabase
from ml.intent_model import IntentClassifier
from ml.sentiment import summarize_sentiment_trajectory
from services.chatbot_orchestrator import ChatbotOrchestrator
from services.event_bus import EventBus
from services.handoff_service import HandoffService
from services.proactive_outreach import ProactiveOutreachEngine
from services.survey_feedback import SurveyFeedbackService


def create_app(db_path: str | None = None, confidence_threshold: float | None = None) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")

    db = SupportDatabase(db_path) if db_path else SupportDatabase()
    intent_clf = IntentClassifier()
    orchestrator = ChatbotOrchestrator(
        db=db,
        intent_classifier=intent_clf,
        confidence_threshold=confidence_threshold,
    )
    proactive_engine = ProactiveOutreachEngine(db=db)
    handoff_service = HandoffService(db=db)
    survey_service = SurveyFeedbackService(db=db, intent_classifier=intent_clf)
    event_bus = EventBus()

    @app.get("/")
    def index():
        return render_template("index.html", settings=SETTINGS)

    @app.get("/api/stream")
    def stream_events():
        return Response(
            stream_with_context(event_bus.stream()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/settings/threshold")
    def update_threshold():
        data = request.get_json(silent=True) or {}
        try:
            new_val = float(data.get("confidence_threshold", orchestrator.scorer.threshold))
        except (TypeError, ValueError):
            return jsonify({"error": "confidence_threshold must be a number"}), 400
        clamped = round(max(0.30, min(0.95, new_val)), 2)
        orchestrator.scorer.threshold = clamped
        event_bus.publish("threshold_updated", {"confidence_threshold": clamped})
        return jsonify({"confidence_threshold": clamped})

    @app.post("/api/demo/reset")
    def reset_demo():
        db.reset_demo_data()
        event_bus.publish("demo_reset", {"status": "reset"})
        return jsonify({"status": "reset", "customers": db.list_customers()})

    @app.get("/api/health")
    def health():
        return jsonify(
            {
                "status": "ok",
                "app_name": SETTINGS.app_name,
                "confidence_threshold": orchestrator.scorer.threshold,
                "backend": orchestrator.adapter.active_backend,
                "model_stats": intent_clf.training_stats,
                "industries": SETTINGS.industries,
                "supported_languages": list(SETTINGS.supported_languages),
            }
        )

    @app.get("/api/customers")
    def list_customers():
        return jsonify({"customers": db.list_customers()})

    @app.get("/api/customers/<customer_id>")
    def get_customer_context(customer_id: str):
        cust = db.get_customer(customer_id)
        if not cust:
            return jsonify({"error": "Customer not found"}), 404
        convs = db.list_conversations(customer_id)
        alerts = db.list_proactive_alerts(customer_id)
        return jsonify(
            {
                "customer": cust,
                "conversations": convs,
                "proactive_alerts": alerts,
            }
        )

    @app.get("/api/conversations/<conversation_id>")
    def get_conversation(conversation_id: str):
        conv = db.get_conversation(conversation_id)
        if not conv:
            return jsonify({"error": "Conversation not found"}), 404
        trajectory = summarize_sentiment_trajectory(conv["messages"])
        handoff = db.get_handoff_by_conversation(conversation_id)
        return jsonify(
            {
                "conversation": conv,
                "sentiment_trajectory": trajectory,
                "handoff": handoff,
            }
        )

    @app.post("/api/chat")
    def chat():
        data = request.get_json(silent=True) or {}
        customer_id = str(data.get("customer_id", "")).strip()
        message = str(data.get("message", "")).strip()
        conversation_id = data.get("conversation_id")

        if not customer_id or not message:
            return jsonify({"error": "Both customer_id and message are required"}), 400

        try:
            result = orchestrator.handle_message(
                customer_id=customer_id,
                message_text=message,
                conversation_id=conversation_id,
            )
            event_bus.publish(
                "chat_message",
                {
                    "conversation_id": result["conversation_id"],
                    "customer_id": customer_id,
                    "status": result["status"],
                },
            )
            if result.get("handoff"):
                event_bus.publish(
                    "handoff_updated",
                    {
                        "handoff_id": result["handoff"]["handoff_id"],
                        "conversation_id": result["conversation_id"],
                        "status": result["handoff"]["status"],
                    },
                )
            return jsonify(result)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404

    @app.get("/api/handoffs")
    def list_handoffs():
        status = request.args.get("status")
        return jsonify({"handoffs": db.list_handoffs(status=status)})

    @app.post("/api/handoffs/<handoff_id>/claim")
    def claim_handoff(handoff_id: str):
        data = request.get_json(silent=True) or {}
        agent_name = str(data.get("agent_name", "Senior Specialist")).strip() or "Senior Specialist"
        updated = handoff_service.claim_handoff(handoff_id, agent_name)
        if not updated:
            return jsonify({"error": "Handoff not found"}), 404
        event_bus.publish(
            "handoff_updated",
            {"handoff_id": handoff_id, "conversation_id": updated["conversation_id"], "status": updated["status"]},
        )
        return jsonify({"handoff": updated})

    @app.post("/api/handoffs/<handoff_id>/reply")
    def reply_handoff(handoff_id: str):
        data = request.get_json(silent=True) or {}
        agent_name = str(data.get("agent_name", "Senior Specialist")).strip() or "Senior Specialist"
        reply_text = str(data.get("reply_text", "")).strip()
        resolve_ticket = bool(data.get("resolve_ticket", False))
        resolution_notes = str(data.get("resolution_notes", "")).strip()

        if not reply_text:
            return jsonify({"error": "reply_text is required"}), 400

        updated = handoff_service.send_agent_reply(
            handoff_id=handoff_id,
            agent_name=agent_name,
            reply_text=reply_text,
            resolve_ticket=resolve_ticket,
            resolution_notes=resolution_notes,
        )
        if not updated:
            return jsonify({"error": "Handoff not found"}), 404
        event_bus.publish(
            "chat_message",
            {
                "conversation_id": updated["conversation_id"],
                "customer_id": updated["customer_id"],
                "sender": "human_agent",
                "status": "agent_resolved" if resolve_ticket else "escalated",
            },
        )
        event_bus.publish(
            "handoff_updated",
            {"handoff_id": handoff_id, "conversation_id": updated["conversation_id"], "status": updated["status"]},
        )
        return jsonify({"handoff": updated})

    @app.get("/api/proactive/alerts")
    def list_proactive_alerts():
        customer_id = request.args.get("customer_id")
        return jsonify({"alerts": db.list_proactive_alerts(customer_id=customer_id)})

    @app.post("/api/proactive/scan")
    def trigger_proactive_scan():
        data = request.get_json(silent=True) or {}
        customer_id = data.get("customer_id")
        alerts = proactive_engine.scan_and_notify(customer_id=customer_id)
        if alerts:
            event_bus.publish("proactive_alert", {"count": len(alerts)})
        return jsonify({"new_alerts": alerts, "total_alerts": db.list_proactive_alerts()})

    @app.post("/api/surveys")
    def submit_survey():
        data = request.get_json(silent=True) or {}
        conversation_id = str(data.get("conversation_id", "")).strip()
        if not conversation_id:
            return jsonify({"error": "conversation_id is required"}), 400
        try:
            csat_score = int(data.get("csat_score", 5))
        except (TypeError, ValueError):
            return jsonify({"error": "csat_score must be an integer 1..5"}), 400
        resolved_confirmed = bool(data.get("resolved_confirmed", True))
        comment = str(data.get("comment", "")).strip()
        corrected_intent = data.get("corrected_intent")

        try:
            res = survey_service.submit_survey(
                conversation_id=conversation_id,
                csat_score=csat_score,
                resolved_confirmed=resolved_confirmed,
                comment=comment,
                corrected_intent=corrected_intent,
            )
            return jsonify(res)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404

    @app.get("/api/analytics")
    def analytics():
        return jsonify(
            {
                "summary": db.get_analytics_summary(),
                "model_stats": intent_clf.training_stats,
                "confidence_threshold": orchestrator.scorer.threshold,
                "feedback_records": db.list_feedback_records(),
            }
        )

    @app.post("/api/model/retrain")
    def retrain_model():
        result = survey_service.retrain_from_feedback()
        return jsonify(result)

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host=SETTINGS.host, port=SETTINGS.port, debug=SETTINGS.debug)
