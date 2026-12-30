"""Reproducible data preparation, validation, and SHA-256 manifest generation."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

VALID_LANGUAGES = frozenset({"fr", "ar", "darija_ar", "darija_lat"})
VALID_KINDS = frozenset({"answer", "clarification", "abstention"})


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8192), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_config(config_path: Path) -> dict[str, Any]:
    with config_path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def validate_and_prepare_dataset(dataset_path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate JSONL evaluation dataset entries and deduplicate by normalized question."""
    errors: list[str] = []
    valid_records: list[dict[str, Any]] = []
    seen_questions: set[str] = set()

    if not dataset_path.is_file():
        return [], [f"Dataset introuvable : {dataset_path}"]

    for line_no, raw_line in enumerate(
        dataset_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"Ligne {line_no} : JSON invalide ({exc})")
            continue
        if not isinstance(item, dict):
            errors.append(f"Ligne {line_no} : objet JSON attendu")
            continue
        for field_name in ("id", "question", "language", "expected_kind"):
            if not item.get(field_name):
                errors.append(f"Ligne {line_no} : champ manquant '{field_name}'")
        lang = item.get("language")
        kind = item.get("expected_kind")
        if lang and lang not in VALID_LANGUAGES:
            errors.append(f"Ligne {line_no} : langue invalide '{lang}'")
        if kind and kind not in VALID_KINDS:
            errors.append(f"Ligne {line_no} : expected_kind invalide '{kind}'")
        norm_q = " ".join(str(item.get("question", "")).casefold().split())
        if norm_q in seen_questions:
            continue
        seen_questions.add(norm_q)
        if not errors or all(f"Ligne {line_no}" not in err for err in errors):
            valid_records.append(item)

    return valid_records, errors


def build_data_manifest(project_root: Path, config_path: Path) -> dict[str, Any]:
    """Build reproducible SHA-256 manifest of corpus PDFs and evaluation dataset."""
    config = load_config(config_path)
    corpus_dir = project_root / config["data"]["raw_corpus_dir"]
    eval_path = project_root / config["data"]["eval_dataset_path"]
    manifest_dir = project_root / config["data"]["prepared_dir"]
    manifest_dir.mkdir(parents=True, exist_ok=True)

    pdf_entries = []
    if corpus_dir.is_dir():
        for pdf in sorted(corpus_dir.rglob("*.pdf")):
            pdf_entries.append(
                {
                    "path": pdf.relative_to(project_root).as_posix(),
                    "size_bytes": pdf.stat().st_size,
                    "sha256": sha256_file(pdf),
                }
            )

    records, errors = validate_and_prepare_dataset(eval_path)
    if errors:
        raise ValueError("Validation du dataset échouée :\n" + "\n".join(errors))

    lang_counts: dict[str, int] = {}
    for rec in records:
        lang_counts[rec["language"]] = lang_counts.get(rec["language"], 0) + 1

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_version": config["pipeline"]["version"],
        "random_seed": config["pipeline"]["random_seed"],
        "corpus": {
            "directory": config["data"]["raw_corpus_dir"],
            "pdf_count": len(pdf_entries),
            "files": pdf_entries,
        },
        "eval_dataset": {
            "path": config["data"]["eval_dataset_path"],
            "sha256": sha256_file(eval_path),
            "record_count": len(records),
            "languages": lang_counts,
        },
    }
    manifest_path = manifest_dir / "data_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest
