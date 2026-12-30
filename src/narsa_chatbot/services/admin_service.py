"""Back-office administration service with PII-safe audit logging."""

from __future__ import annotations

from typing import Any

from narsa_chatbot.db.models import AuditLogRecord
from narsa_chatbot.db.repository import (
    create_audit_log,
    delete_conversation,
    get_admin_stats,
    get_conversation,
    get_conversation_history,
    list_feedbacks_for_conversation,
)


def log_admin_action(
    *,
    actor: dict[str, Any],
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    create_audit_log(
        AuditLogRecord(
            actor_user_id=actor["id"],
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
            ip_address=ip_address,
        )
    )


def get_dashboard_overview() -> dict[str, Any]:
    return get_admin_stats()


def get_conversation_detail(session_id: str) -> dict[str, Any] | None:
    conversation = get_conversation(session_id)
    if conversation is None:
        return None
    conversation.pop("clarification_state", None)
    messages = get_conversation_history(session_id, limit=500)
    feedbacks = list_feedbacks_for_conversation(session_id)
    return {
        "conversation": conversation,
        "messages": messages,
        "feedbacks": feedbacks,
    }


def remove_conversation(
    session_id: str, *, actor: dict[str, Any], ip_address: str | None = None
) -> bool:
    deleted = delete_conversation(session_id)
    if deleted:
        log_admin_action(
            actor=actor,
            action="delete_conversation",
            resource_type="conversation",
            resource_id=session_id,
            ip_address=ip_address,
        )
    return deleted
