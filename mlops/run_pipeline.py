"""Single-command orchestrator for Kaoutar's complementary MLOps pipeline."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mlops.data_prep import build_data_manifest, load_config
from mlops.evaluate import evaluate_rag_pipeline
from mlops.model_registry import register_version


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "mlops" / "config" / "pipeline_config.yaml",
    )
    parser.add_argument(
        "--step",
        choices=("all", "prep", "eval", "register"),
        default="all",
    )
    parser.add_argument("--version", default="rag-v2.0.0-backend-integrated")
    parser.add_argument(
        "--stage",
        choices=("staging", "production", "archived"),
        default="staging",
    )
    parser.add_argument("--mlflow-run-id", default=None)
    args = parser.parse_args()

    config = load_config(args.config)
    manifest = build_data_manifest(PROJECT_ROOT, args.config)
    print(
        f"[PREP] Manifest généré : {manifest['eval_dataset']['record_count']} exemples, "
        f"{manifest['corpus']['pdf_count']} PDF(s)."
    )
    if args.step == "prep":
        return 0

    eval_summary = evaluate_rag_pipeline(
        project_root=PROJECT_ROOT,
        eval_dataset_path=PROJECT_ROOT / config["data"]["eval_dataset_path"],
        output_dir=PROJECT_ROOT / config["evaluation"]["output_dir"],
        min_language_accuracy=config["evaluation"]["min_language_accuracy"],
        max_p95_latency_ms=config["evaluation"]["max_p95_latency_ms"],
    )
    print(
        f"[EVAL] Langue={eval_summary['language_accuracy']*100:.1f}%, "
        f"Tour={eval_summary['turn_kind_accuracy']*100:.1f}%, "
        f"p95={eval_summary['latency_p95_ms']} ms, "
        f"gate={'PASS' if eval_summary['quality_gate_passed'] else 'FAIL'}"
    )
    if args.step == "eval":
        return 0 if eval_summary["quality_gate_passed"] else 1

    metrics = {
        "language_accuracy": eval_summary["language_accuracy"],
        "turn_kind_accuracy": eval_summary["turn_kind_accuracy"],
        "keyword_recall": eval_summary["keyword_recall"],
        "latency_mean_ms": eval_summary["latency_mean_ms"],
        "latency_p95_ms": eval_summary["latency_p95_ms"],
        "quality_gate_passed": eval_summary["quality_gate_passed"],
    }
    entry = register_version(
        project_root=PROJECT_ROOT,
        registry_path=PROJECT_ROOT / config["registry"]["manifest_path"],
        version_tag=args.version,
        config=config,
        data_manifest=manifest,
        metrics=metrics,
        stage=args.stage,
        mlflow_run_id=args.mlflow_run_id,
    )
    print(
        f"[REGISTER] Version '{entry['version']}' enregistrée "
        f"(stage={entry['stage']}, commit={entry['git_commit']})."
    )
    return 0 if eval_summary["quality_gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
