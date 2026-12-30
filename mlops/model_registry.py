"""Lightweight JSON model version registry (complements Hajar's MLflow setup)."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_STAGES = frozenset({"staging", "production", "archived"})


def _current_git_sha(project_root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        return result.stdout.strip() if result.returncode == 0 else "unknown"
    except OSError:
        return "unknown"


def load_registry(registry_path: Path) -> dict[str, Any]:
    if not registry_path.is_file():
        return {"schema_version": 1, "versions": []}
    return json.loads(registry_path.read_text(encoding="utf-8"))


def register_version(
    *,
    project_root: Path,
    registry_path: Path,
    version_tag: str,
    config: dict[str, Any],
    data_manifest: dict[str, Any],
    metrics: dict[str, Any],
    stage: str = "staging",
    mlflow_run_id: str | None = None,
) -> dict[str, Any]:
    """Append a reproducible version entry linking code SHA, data hash, and metrics."""
    if stage not in VALID_STAGES:
        raise ValueError(f"Stage invalide : {stage}")
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry = load_registry(registry_path)

    entry = {
        "version": version_tag,
        "registered_at": datetime.now(timezone.utc).isoformat(),
        "stage": stage,
        "git_commit": _current_git_sha(project_root),
        "embedding_model": config["model"]["embedding_model"],
        "embedding_revision": config["model"]["embedding_revision"],
        "generation_mode": config["model"]["generation_mode"],
        "minimum_cosine": config["model"]["minimum_cosine"],
        "corpus_pdf_count": data_manifest["corpus"]["pdf_count"],
        "eval_dataset_sha256": data_manifest["eval_dataset"]["sha256"],
        "metrics": metrics,
        "mlflow_run_id": mlflow_run_id,
    }
    registry["versions"] = [
        item for item in registry["versions"] if item["version"] != version_tag
    ]
    registry["versions"].append(entry)
    registry_path.write_text(
        json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return entry
