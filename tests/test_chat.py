from fastapi.testclient import TestClient

from narsa_chatbot.api.main import app
from rag import service as rag_service


def test_chat_returns_the_rag_answer_and_sources(monkeypatch):
    question = "Quel est le tarif du contrôle complémentaire pour un autocar ?"

    def answer(message):
        assert message == question
        return rag_service.RagResult(
            answer="Autocars | 400 | 140",
            sources=[rag_service.Source("Contrôle technique.pdf", 4, 4, "tariff-table")],
            confident=True,
        )

    monkeypatch.setattr(rag_service, "answer", answer)
    with TestClient(app) as client:
        response = client.post("/chat", json={"message": question})

    assert response.status_code == 200
    assert response.json() == {
        "answer": "Autocars | 400 | 140",
        "status": "ok",
        "language": "fr",
        "sources": [
            {
                "document": "Contrôle technique.pdf",
                "page_start": 4,
                "page_end": 4,
                "chunk_id": "tariff-table",
            }
        ],
        "confident": True,
    }
