"""Integration tests between backend adapter and Hajar's real RAG engine."""

from __future__ import annotations

from unittest.mock import patch

from narsa_chatbot.services import rag_adapter


def test_rag_health_reports_ok():
    info = rag_adapter.get_rag_health()
    assert info["status"] == "ok"
    assert "mode" in info


def test_rag_greeting_and_multilingual_detection():
    fr_greet = rag_adapter.ask_rag_engine("Bonjour")
    assert fr_greet.status == "success"
    assert fr_greet.detected_language == "fr"
    assert "NARSA" in fr_greet.answer

    ar_q = rag_adapter.ask_rag_engine("ما هي الوثائق المطلوبة لتجديد رخصة السياقة؟")
    assert ar_q.detected_language == "ar"
    assert ar_q.status == "fallback"

    darija_q = rag_adapter.ask_rag_engine("kifach njdded permi diali")
    assert darija_q.detected_language == "darija_lat"
    assert darija_q.status == "fallback"


def test_rag_clarification_state_roundtrip():
    turn1 = rag_adapter.ask_rag_engine("Je veux changer mon permis de conduire")
    assert turn1.status == "clarification"
    assert turn1.clarification_state is not None
    assert "renewal" in turn1.clarification_state["ambiguity"]["options"]

    # Second turn chooses option 1 using the persisted JSON state.
    turn2 = rag_adapter.ask_rag_engine(
        "1", clarification_state_data=turn1.clarification_state
    )
    assert turn2.status in {"success", "fallback"}
    assert turn2.clarification_state is None


def test_rag_adapter_handles_engine_exception():
    def _boom(_question, _state=None):
        raise RuntimeError("Simulated RAG crash")

    modules = rag_adapter._load_rag_modules()
    modules["answer_turn"] = _boom
    with patch.object(rag_adapter, "_load_rag_modules", return_value=modules):
        result = rag_adapter.ask_rag_engine("Bonjour")
    assert result.status == "error"
    assert result.confident is False
    assert "Simulated RAG crash" not in result.answer


def test_rag_adapter_handles_invalid_persisted_state():
    modules = rag_adapter._load_rag_modules()
    assert rag_adapter.deserialize_clarification_state({"bad": "data"}, modules) is None
    assert rag_adapter.deserialize_clarification_state(None, modules) is None
