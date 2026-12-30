"""Unit tests for Pydantic request/response schemas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from narsa_chatbot.api.schemas import (
    ChatRequest,
    FaqCreateRequest,
    FeedbackRequest,
    RegisterRequest,
)


def test_chat_request_validation():
    req = ChatRequest(message="  Bonjour  ", language="fr")
    assert req.message == "Bonjour"

    with pytest.raises(ValidationError):
        ChatRequest(message="   ", language="fr")

    with pytest.raises(ValidationError):
        ChatRequest(message="Hello", language="klingon")

    with pytest.raises(ValidationError):
        ChatRequest(message="x" * 2001, language="fr")


def test_feedback_request_bounds():
    ok = FeedbackRequest(session_id="abc", rating=5, comment="Top")
    assert ok.rating == 5
    with pytest.raises(ValidationError):
        FeedbackRequest(session_id="abc", rating=0)
    with pytest.raises(ValidationError):
        FeedbackRequest(session_id="abc", rating=6)


def test_register_request_validation():
    ok = RegisterRequest(
        username="user_01", email="USER@Example.MA", password="Password123!"
    )
    assert ok.email == "user@example.ma"

    with pytest.raises(ValidationError):
        RegisterRequest(username="ab", email="a@b.ma", password="Password123!")
    with pytest.raises(ValidationError):
        RegisterRequest(username="valid_user", email="not-an-email", password="Password123!")
    with pytest.raises(ValidationError):
        RegisterRequest(username="valid_user", email="a@b.ma", password="123")


def test_faq_create_request_validation():
    faq = FaqCreateRequest(
        question="Comment obtenir le permis ?",
        answer="Déposer votre dossier auprès d'une agence NARSA.",
        language="fr",
        category="permis",
    )
    assert faq.validated is False
    with pytest.raises(ValidationError):
        FaqCreateRequest(question="?", answer="a", language="fr")
