"""Platform analytics and knowledge-base document endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Security

from api.dependencies import get_db, get_intent_classifier, get_orchestrator
from api.errors import EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.analytics import (
    AnalyticsResponse,
    KBDocCreateRequest,
    KBDocDeleteResponse,
    KBDocSchema,
    KBDocUpdateRequest,
    WorkflowCreateRequest,
    WorkflowDeleteResponse,
    WorkflowSchema,
    WorkflowUpdateRequest,
)
from api.schemas.common import PaginatedResponse, PaginationParams
from api.security import Principal, require_scope
from db.database import SupportDatabase
from ml.intent_model import IntentClassifier
from services.chatbot_orchestrator import ChatbotOrchestrator

router = APIRouter(tags=["Analytics & Knowledge Base"])


def _reload_rag(db: SupportDatabase, orchestrator: ChatbotOrchestrator) -> None:
    orchestrator.rag.reload(db.list_kb_docs(), workflows=db.get_workflows_map())


@router.get("/analytics", response_model=AnalyticsResponse)
def analytics(
    _principal: Principal = Security(require_scope("analytics:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    intent_clf: IntentClassifier = Depends(get_intent_classifier),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Return platform KPIs, intent model metrics, confidence threshold, and feedback records."""
    return {
        "summary": db.get_analytics_summary(),
        "model_stats": intent_clf.training_stats,
        "confidence_threshold": orchestrator.scorer.threshold,
        "feedback_records": db.list_feedback_records(),
    }


@router.get("/kb/docs", response_model=PaginatedResponse[KBDocSchema])
def list_kb_docs(
    industry: str | None = Query(default=None, description="Optional industry vertical filter"),
    pagination: PaginationParams = Depends(),
    _principal: Principal = Security(require_scope("kb:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return a paginated list of product policy documents with linked workflows."""
    workflows_map = db.get_workflows_map()
    docs = [
        {
            **doc,
            "workflow": workflows_map.get(doc["intent"], {}),
        }
        for doc in db.list_kb_docs(industry=industry)
    ]
    items = docs[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(docs),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.get("/kb/docs/{doc_id}", response_model=KBDocSchema)
def get_kb_doc(
    doc_id: str,
    _principal: Principal = Security(require_scope("kb:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Fetch a single knowledge-base policy document and its linked workflow."""
    doc = db.get_kb_doc(doc_id)
    if not doc:
        raise EntityNotFoundError(f"KB document {doc_id} not found")
    return {
        **doc,
        "workflow": db.get_workflow(doc["intent"]) or {},
    }


@router.post("/kb/docs", status_code=201, response_model=KBDocSchema)
def create_kb_doc(
    payload: KBDocCreateRequest,
    _principal: Principal = Security(require_scope("kb:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Create a knowledge-base document and immediately refresh the live RAG index."""
    doc = db.create_kb_doc(payload.model_dump())
    _reload_rag(db, orchestrator)
    return {
        **doc,
        "workflow": db.get_workflow(doc["intent"]) or {},
    }


@router.put("/kb/docs/{doc_id}", response_model=KBDocSchema)
def update_kb_doc(
    doc_id: str,
    payload: KBDocUpdateRequest,
    _principal: Principal = Security(require_scope("kb:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Update a knowledge-base document and immediately refresh the live RAG index."""
    doc = db.update_kb_doc(doc_id, **payload.model_dump())
    if not doc:
        raise EntityNotFoundError(f"KB document {doc_id} not found")
    _reload_rag(db, orchestrator)
    return {
        **doc,
        "workflow": db.get_workflow(doc["intent"]) or {},
    }


@router.delete("/kb/docs/{doc_id}", response_model=KBDocDeleteResponse)
def delete_kb_doc(
    doc_id: str,
    _principal: Principal = Security(require_scope("kb:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Delete a knowledge-base document and immediately refresh the live RAG index."""
    if not db.delete_kb_doc(doc_id):
        raise EntityNotFoundError(f"KB document {doc_id} not found")
    _reload_rag(db, orchestrator)
    return {"deleted": True, "doc_id": doc_id}


@router.get("/workflows", response_model=PaginatedResponse[WorkflowSchema])
def list_workflows(
    pagination: PaginationParams = Depends(),
    _principal: Principal = Security(require_scope("kb:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return a paginated list of resolution workflows."""
    all_workflows = db.list_workflows()
    items = all_workflows[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(all_workflows),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.get("/workflows/{intent}", response_model=WorkflowSchema)
def get_workflow(
    intent: str,
    _principal: Principal = Security(require_scope("kb:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Fetch a single resolution workflow by intent."""
    wf = db.get_workflow(intent)
    if not wf:
        raise EntityNotFoundError(f"Workflow {intent} not found")
    return wf


@router.post("/workflows", status_code=201, response_model=WorkflowSchema)
def create_workflow(
    payload: WorkflowCreateRequest,
    _principal: Principal = Security(require_scope("kb:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Create a resolution workflow and immediately synchronize RAG workflow metadata."""
    wf = db.create_workflow(payload.model_dump())
    _reload_rag(db, orchestrator)
    return wf


@router.put("/workflows/{intent}", response_model=WorkflowSchema)
def update_workflow(
    intent: str,
    payload: WorkflowUpdateRequest,
    _principal: Principal = Security(require_scope("kb:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Update a resolution workflow and immediately synchronize RAG workflow metadata."""
    wf = db.update_workflow(intent, **payload.model_dump())
    if not wf:
        raise EntityNotFoundError(f"Workflow {intent} not found")
    _reload_rag(db, orchestrator)
    return wf


@router.delete("/workflows/{intent}", response_model=WorkflowDeleteResponse)
def delete_workflow(
    intent: str,
    _principal: Principal = Security(require_scope("kb:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Delete a resolution workflow and immediately synchronize RAG workflow metadata."""
    if not db.delete_workflow(intent):
        raise EntityNotFoundError(f"Workflow {intent} not found")
    _reload_rag(db, orchestrator)
    return {"deleted": True, "intent": intent}
