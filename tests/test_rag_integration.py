"""Integration tests between backend adapter and Hajar's real RAG engine."""

from __future__ import annotations

from unittest.mock import patch

from narsa_chatbot.services import rag_adapter


def test_rag_health_reports_ok():
    info = rag_adapter.get_rag_health()
    assert info["status"] == "ok"
    assert "mode" in info


def test_rag_greeting_and_multilingual_detection():
    rag_adapter.warm_rag_engine()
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


def test_french_fin_is_not_misclassified_as_darija():
    from rag.retrieval.query import detect_query_language

    assert (
        detect_query_language(
            "Les véhicules passent le contrôle avant la fin de la cinquième année"
        )
        == "fr"
    )
    assert detect_query_language("fin lpermi") == "darija_lat"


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


def test_rag_answers_from_real_narsa_pdfs():
    """Questions grounded in Hajar's official PDFs must return a sourced excerpt."""
    rag_adapter.warm_rag_engine()
    points = rag_adapter.ask_rag_engine(
        "Quel est le capital de points pendant la periode probatoire "
        "des categories A1 A et B ?"
    )
    assert points.status == "success"
    assert points.confident is True
    assert points.sources
    assert "Permis" in points.sources[0]["document"]
    folded = points.answer.casefold()
    assert "vingt" in folded or "20" in points.answer

    control = rag_adapter.ask_rag_engine(
        "Les vehicules particuliers passent le premier controle technique "
        "avant la fin de la cinquieme annee apres la premiere mise en circulation"
    )
    assert control.status == "success"
    assert control.confident is True
    assert control.sources
    assert "Contrôle technique" in control.sources[0]["document"]

    seniors = rag_adapter.ask_rag_engine(
        "Les conducteurs ages de plus de 65 ans doivent renouveler la visite medicale"
    )
    assert seniors.status == "success"
    assert seniors.sources
    assert "65" in seniors.sources[0]["document"]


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
