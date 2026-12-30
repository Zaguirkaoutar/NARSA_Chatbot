"""Parse real JMeter CSV .jtl outputs into summary JSON and Markdown report."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

SCENARIOS = [
    ("baseline_5u", "Baseline (5 utilisateurs virtuels, ramp-up 3s, 2 boucles)"),
    ("load_20u", "Charge (20 utilisateurs virtuels, ramp-up 10s, 3 boucles)"),
    ("rampup_50u", "Montée en charge (50 utilisateurs virtuels, ramp-up 15s, 2 boucles)"),
    ("admin_10u", "Back-office Admin JWT (10 utilisateurs virtuels, ramp-up 5s, 2 boucles)"),
]


def summarize_jtl(jtl_path: Path) -> dict | None:
    if not jtl_path.is_file():
        return None
    rows = []
    with jtl_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            rows.append(row)
    if not rows:
        return None

    elapsed_all = [float(r["elapsed"]) for r in rows]
    timestamps = [int(r["timeStamp"]) for r in rows]
    end_times = [int(r["timeStamp"]) + int(r["elapsed"]) for r in rows]
    duration_s = max((max(end_times) - min(timestamps)) / 1000.0, 0.001)
    errors = [r for r in rows if r["success"].lower() != "true"]

    status_counts: dict[str, int] = defaultdict(int)
    by_label: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        status_counts[r["responseCode"]] += 1
        by_label[r["label"]].append(r)

    endpoints = []
    for label in sorted(by_label):
        grp = by_label[label]
        vals = [float(r["elapsed"]) for r in grp]
        err_cnt = sum(1 for r in grp if r["success"].lower() != "true")
        endpoints.append(
            {
                "label": label,
                "samples": len(grp),
                "errors": err_cnt,
                "error_pct": round(err_cnt / len(grp) * 100, 2),
                "min_ms": round(float(np.min(vals)), 1),
                "avg_ms": round(float(np.mean(vals)), 1),
                "p50_ms": round(float(np.percentile(vals, 50)), 1),
                "p90_ms": round(float(np.percentile(vals, 90)), 1),
                "p95_ms": round(float(np.percentile(vals, 95)), 1),
                "p99_ms": round(float(np.percentile(vals, 99)), 1),
                "max_ms": round(float(np.max(vals)), 1),
            }
        )

    return {
        "samples": len(rows),
        "errors": len(errors),
        "error_pct": round(len(errors) / len(rows) * 100, 2),
        "duration_s": round(duration_s, 2),
        "throughput_rps": round(len(rows) / duration_s, 2),
        "avg_ms": round(float(np.mean(elapsed_all)), 1),
        "p50_ms": round(float(np.percentile(elapsed_all, 50)), 1),
        "p90_ms": round(float(np.percentile(elapsed_all, 90)), 1),
        "p95_ms": round(float(np.percentile(elapsed_all, 95)), 1),
        "p99_ms": round(float(np.percentile(elapsed_all, 99)), 1),
        "min_ms": round(float(np.min(elapsed_all)), 1),
        "max_ms": round(float(np.max(elapsed_all)), 1),
        "http_codes": dict(sorted(status_counts.items())),
        "endpoints": endpoints,
    }


def main() -> None:
    report_root = Path(__file__).resolve().parents[3] / "reports" / "jmeter"
    summary: dict[str, dict] = {}
    lines = [
        "# Rapport de performance Apache JMeter 5.6.3 — NARSA Chatbot API",
        "",
        "Tests exécutés réellement contre l'API FastAPI (`http://127.0.0.1:8000`) "
        "connectée à PostgreSQL 17 et au moteur RAG de Hajar (mode extractif).",
        "",
        "## Synthèse globale par scénario",
        "",
        "| Scénario | Requêtes | Erreurs (%) | Durée (s) | Throughput (req/s) | Moy. (ms) | p50 (ms) | p95 (ms) | Max (ms) | Codes HTTP |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for tag, title in SCENARIOS:
        stats = summarize_jtl(report_root / tag / "results.jtl")
        if stats is None:
            continue
        summary[tag] = {"title": title, **stats}
        codes = ", ".join(f"{k}:{v}" for k, v in stats["http_codes"].items())
        lines.append(
            f"| **{tag}** | {stats['samples']} | {stats['error_pct']}% ({stats['errors']}) "
            f"| {stats['duration_s']} | {stats['throughput_rps']} | {stats['avg_ms']} "
            f"| {stats['p50_ms']} | {stats['p95_ms']} | {stats['max_ms']} | {codes} |"
        )

    for tag, data in summary.items():
        lines.extend(
            [
                "",
                f"## Détail : {data['title']} (`{tag}`)",
                "",
                "| Endpoint | Req. | Erreurs (%) | Min (ms) | Moy. (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for ep in data["endpoints"]:
            lines.append(
                f"| `{ep['label']}` | {ep['samples']} | {ep['error_pct']}% "
                f"| {ep['min_ms']} | {ep['avg_ms']} | {ep['p50_ms']} "
                f"| {ep['p90_ms']} | {ep['p95_ms']} | {ep['p99_ms']} | {ep['max_ms']} |"
            )

    lines.extend(
        [
            "",
            "## Tableaux de bord HTML JMeter générés",
            "",
            *[
                f"- `{tag}/html_dashboard/index.html` (`{tag}/results.jtl`)"
                for tag in summary
            ],
            "",
            "## Analyse des performances et recommandations",
            "",
            "- Les requêtes sont exécutées de bout en bout avec persistance PostgreSQL réelle.",
            "- En cas de montée en charge supérieure (100+ utilisateurs simultanés) ou "
            "d'activation des embeddings denses/LLM, envisager un pool de connexions "
            "`psycopg_pool.ConnectionPool`, plusieurs workers Uvicorn/Gunicorn et un "
            "cache/rate-limiter partagé (Redis).",
        ]
    )

    (report_root / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (report_root / "JMETER_REPORT.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    print(f"Report written to {report_root / 'JMETER_REPORT.md'}")


if __name__ == "__main__":
    main()
