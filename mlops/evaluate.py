"""Reproducible evaluation harness compatible with Hajar's `rag.service`."""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


def evaluate_rag_pipeline(
    *,
    project_root: Path,
    eval_dataset_path: Path,
    output_dir: Path,
    min_language_accuracy: float = 0.80,
    max_p95_latency_ms: float = 500.0,
) -> dict[str, Any]:
    """Run real predictions through Hajar's RAG service and save JSON/MD reports."""
    src_path = str(project_root / "src")
    if src_path not in sys.path:
        sys.path.insert(0, src_path)

    from rag.retrieval.query import detect_query_language
    from rag.service import answer_turn

    # Load the PDF corpus once before measuring, so p95 reflects steady-state retrieval.
    answer_turn("Quelle est la météo demain à Rabat ?")

    records = [
        json.loads(line)
        for line in eval_dataset_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not records:
        raise ValueError("Le jeu d'évaluation est vide.")

    latencies: list[float] = []
    lang_correct = 0
    kind_correct = 0
    keyword_hits = 0
    keyword_total = 0
    details: list[dict[str, Any]] = []

    for item in records:
        question = item["question"]
        t0 = time.perf_counter()
        detected_lang = detect_query_language(question)
        turn = answer_turn(question)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        latencies.append(elapsed_ms)

        is_lang_ok = detected_lang == item["language"]
        is_kind_ok = turn.kind == item["expected_kind"]
        lang_correct += int(is_lang_ok)
        kind_correct += int(is_kind_ok)

        expected_kw = item.get("expected_keywords") or []
        ans_lower = turn.result.answer.casefold()
        hits = [kw for kw in expected_kw if kw.casefold() in ans_lower]
        keyword_hits += len(hits)
        keyword_total += len(expected_kw)

        details.append(
            {
                "id": item["id"],
                "category": item.get("category", "general"),
                "expected_language": item["language"],
                "detected_language": detected_lang,
                "language_ok": is_lang_ok,
                "expected_kind": item["expected_kind"],
                "actual_kind": turn.kind,
                "kind_ok": is_kind_ok,
                "keyword_hits": f"{len(hits)}/{len(expected_kw)}",
                "latency_ms": elapsed_ms,
            }
        )

    total = len(records)
    lang_acc = round(lang_correct / total, 4)
    kind_acc = round(kind_correct / total, 4)
    kw_rate = round(keyword_hits / keyword_total, 4) if keyword_total else 1.0
    p50_ms = round(float(np.percentile(latencies, 50)), 3)
    p95_ms = round(float(np.percentile(latencies, 95)), 3)
    mean_ms = round(float(np.mean(latencies)), 3)

    quality_gate_passed = (
        lang_acc >= min_language_accuracy and p95_ms <= max_p95_latency_ms
    )

    summary = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "total_samples": total,
        "language_accuracy": lang_acc,
        "turn_kind_accuracy": kind_acc,
        "keyword_recall": kw_rate,
        "latency_mean_ms": mean_ms,
        "latency_p50_ms": p50_ms,
        "latency_p95_ms": p95_ms,
        "quality_gate_passed": quality_gate_passed,
        "thresholds": {
            "min_language_accuracy": min_language_accuracy,
            "max_p95_latency_ms": max_p95_latency_ms,
        },
        "details": details,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "latest_evaluation.json"
    md_path = output_dir / "latest_evaluation.md"
    json_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    lines = [
        "# Rapport d'évaluation MLOps — NARSA RAG",
        "",
        f"- **Date (UTC)** : `{summary['evaluated_at']}`",
        f"- **Échantillons évalués** : {total}",
        f"- **Précision détection de langue** : {lang_acc * 100:.1f}%",
        f"- **Précision type de tour (`answer`/`clarification`/`abstention`)** : {kind_acc * 100:.1f}%",
        f"- **Rappel mots-clés** : {kw_rate * 100:.1f}%",
        f"- **Latence moyenne / p50 / p95** : {mean_ms} ms / {p50_ms} ms / {p95_ms} ms",
        f"- **Quality gate** : {'PASS' if quality_gate_passed else 'FAIL'}",
        "",
        (
            "> Note : évaluation extractive sur le corpus PDF présent dans `data/raw/`. "
            "Le suivi MLflow reste géré séparément par Hajar."
        ),
        "",
        "| ID | Catégorie | Langue (att./dét.) | Tour (att./obt.) | Mots-clés | Latence (ms) |",
        "|---|---|---|---|---|---|",
    ]
    for row in details:
        lines.append(
            f"| {row['id']} | {row['category']} | "
            f"{row['expected_language']}/{row['detected_language']} | "
            f"{row['expected_kind']}/{row['actual_kind']} | "
            f"{row['keyword_hits']} | {row['latency_ms']} |"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary
