from pytest import mark

from rag import service
from rag.chunking import Chunk


@mark.parametrize(
    ("question", "expected_match"),
    [
        ("Quel est le tarif du contrôle complémentaire pour un autocar ?", True),
        ("1. Quel est le tarif du contrôle complémentaire pour un autocar ?", True),
        ("Quel est le prix de la contre-visite d’un autocar ?", True),
        ("Combien coûte la contre-visite d’un autocar ?", True),
        ("2) Combien coûte la contre-visite d’un autocar ?", True),
        ("Quel est le tarif du contrôle complémentaire pour un autocar de 12 places ?", False),
        ("Combien coûte la contre-visite d’un train ?", False),
    ],
)
def test_local_retrieval_normalizes_questions(monkeypatch, tmp_path, question, expected_match):
    passage = Chunk(
        chunk_id="autocar-fee",
        document_id="sample.pdf",
        document_name="sample.pdf",
        page_start=1,
        page_end=1,
        section=None,
        content="Le tarif du contrôle complémentaire pour un autocar est de 140 DH HT.",
        block_ids=(),
        metadata={},
    )
    monkeypatch.setattr(service, "CORPUS", tmp_path)
    monkeypatch.setattr(service, "read_corpus", lambda root, files: [passage])
    monkeypatch.delenv("NARSA_CHROMA_DIR", raising=False)
    monkeypatch.setenv("NARSA_LLM_PROVIDER", "disabled")

    result = service.answer(question)

    assert result.confident is expected_match
    assert [source.chunk_id for source in result.sources] == (
        [passage.chunk_id] if expected_match else []
    )
