"""Protected back-office administration API routes."""

from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from narsa_chatbot.api.schemas import (
    AdminUserUpdateRequest,
    FaqCreateRequest,
    FaqResponse,
    FaqUpdateRequest,
    PaginatedResponse,
    UserResponse,
)
from narsa_chatbot.db.models import FaqRecord
from narsa_chatbot.db.repository import (
    create_faq_entry,
    delete_faq_entry,
    list_audit_logs,
    list_conversations,
    list_faq_entries,
    list_feedbacks,
    list_users,
    update_faq_entry,
    update_user_admin,
)
from narsa_chatbot.security.auth import require_admin, require_staff
from narsa_chatbot.services.admin_service import (
    get_conversation_detail,
    get_dashboard_overview,
    log_admin_action,
    remove_conversation,
)

router = APIRouter(prefix="/admin/api", tags=["admin"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/stats")
def stats(actor: dict[str, Any] = Depends(require_staff)):
    """Return real-time KPIs and analytics for the admin dashboard."""
    return get_dashboard_overview()


@router.get("/users", response_model=PaginatedResponse)
def admin_list_users(
    search: str | None = Query(default=None, max_length=100),
    role: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(require_staff),
):
    items, total = list_users(search=search, role=role, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.patch("/users/{user_id}", response_model=UserResponse)
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdateRequest,
    request: Request,
    actor: dict[str, Any] = Depends(require_admin),
):
    if user_id == actor["id"] and payload.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Un administrateur ne peut pas se désactiver lui-même.",
        )
    try:
        updated = update_user_admin(
            user_id, is_active=payload.is_active, role=payload.role
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.")
    log_admin_action(
        actor=actor,
        action="update_user",
        resource_type="user",
        resource_id=str(user_id),
        details=payload.model_dump(exclude_none=True),
        ip_address=_client_ip(request),
    )
    return updated


@router.get("/conversations", response_model=PaginatedResponse)
def admin_list_conversations(
    search: str | None = Query(default=None, max_length=100),
    language: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    has_feedback: bool | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(require_staff),
):
    items, total = list_conversations(
        search=search,
        language=language,
        status=status_filter,
        has_feedback=has_feedback,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/conversations/{session_id}")
def admin_get_conversation(
    session_id: str,
    actor: dict[str, Any] = Depends(require_staff),
):
    detail = get_conversation_detail(session_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    return detail


@router.delete("/conversations/{session_id}")
def admin_delete_conversation(
    session_id: str,
    request: Request,
    actor: dict[str, Any] = Depends(require_admin),
):
    if not remove_conversation(session_id, actor=actor, ip_address=_client_ip(request)):
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    return {"message": "Conversation supprimée.", "session_id": session_id}


@router.get("/feedbacks", response_model=PaginatedResponse)
def admin_list_feedbacks(
    rating: int | None = Query(default=None, ge=1, le=5),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(require_staff),
):
    items, total = list_feedbacks(rating=rating, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/faq", response_model=PaginatedResponse)
def admin_list_faq(
    language: str | None = Query(default=None),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(require_staff),
):
    items, total = list_faq_entries(
        language=language,
        category=category,
        search=search,
        validated_only=False,
        active_only=False,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("/faq", response_model=FaqResponse, status_code=status.HTTP_201_CREATED)
def admin_create_faq(
    payload: FaqCreateRequest,
    request: Request,
    actor: dict[str, Any] = Depends(require_admin),
):
    created = create_faq_entry(FaqRecord(**payload.model_dump()))
    log_admin_action(
        actor=actor,
        action="create_faq",
        resource_type="faq",
        resource_id=str(created["id"]),
        details={"language": created["language"], "category": created["category"]},
        ip_address=_client_ip(request),
    )
    return created


@router.put("/faq/{faq_id}", response_model=FaqResponse)
def admin_update_faq(
    faq_id: int,
    payload: FaqUpdateRequest,
    request: Request,
    actor: dict[str, Any] = Depends(require_admin),
):
    updated = update_faq_entry(faq_id, payload.model_dump(exclude_none=True))
    if updated is None:
        raise HTTPException(status_code=404, detail="Entrée FAQ introuvable.")
    log_admin_action(
        actor=actor,
        action="update_faq",
        resource_type="faq",
        resource_id=str(faq_id),
        details={"validated": updated["validated"], "is_active": updated["is_active"]},
        ip_address=_client_ip(request),
    )
    return updated


@router.delete("/faq/{faq_id}")
def admin_delete_faq(
    faq_id: int,
    request: Request,
    actor: dict[str, Any] = Depends(require_admin),
):
    if not delete_faq_entry(faq_id):
        raise HTTPException(status_code=404, detail="Entrée FAQ introuvable.")
    log_admin_action(
        actor=actor,
        action="delete_faq",
        resource_type="faq",
        resource_id=str(faq_id),
        ip_address=_client_ip(request),
    )
    return {"message": "Entrée FAQ supprimée.", "id": faq_id}


@router.get("/audit-logs", response_model=PaginatedResponse)
def admin_list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(require_staff),
):
    items, total = list_audit_logs(limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/export/conversations")
def admin_export_conversations(
    request: Request,
    actor: dict[str, Any] = Depends(require_admin),
):
    """Export anonymized conversation metadata as CSV (audit logged)."""
    items, _ = list_conversations(limit=1000, offset=0)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "session_id",
            "language",
            "status",
            "message_count",
            "avg_rating",
            "feedback_count",
            "created_at",
            "updated_at",
        ]
    )
    for row in items:
        writer.writerow(
            [
                row["id"],
                row["session_id"],
                row["language"],
                row["status"],
                row["message_count"],
                row["avg_rating"] if row["avg_rating"] is not None else "",
                row["feedback_count"],
                row["created_at"].isoformat() if row["created_at"] else "",
                row["updated_at"].isoformat() if row["updated_at"] else "",
            ]
        )
    log_admin_action(
        actor=actor,
        action="export_conversations",
        resource_type="conversation",
        details={"exported_count": len(items)},
        ip_address=_client_ip(request),
    )
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": "attachment; filename=narsa_conversations_export.csv"
        },
    )
