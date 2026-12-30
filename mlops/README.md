# MLOps complémentaire — NARSA AI Assistant

Ce module structure la partie **MLOps complémentaire** (Kaoutar), **sans remplacer ni modifier la configuration MLflow réalisée par Hajar**.

## Contenu
- `config/pipeline_config.yaml` : configuration versionnée (modèle `intfloat/multilingual-e5-small`, révision exacte de Hajar, seuils qualité).
- `schemas/dataset_schema.json` : schéma de validation du jeu d'évaluation JSONL.
- `data_prep.py` : validation, déduplication et empreintes SHA-256 du corpus et du jeu d'évaluation (`mlops/manifests/data_manifest.json`).
- `evaluate.py` : évaluation reproductible branchée directement sur `rag.service.answer_turn` et `rag.retrieval.query.detect_query_language`.
- `model_registry.py` : registre de versions JSON (`mlops/manifests/model_versions.json`) liant commit Git, hash dataset, métriques et `mlflow_run_id` optionnel.
- `run_pipeline.py` : orchestrateur exécutable en une commande.

## Exécution
```bash
python mlops/run_pipeline.py --step all --version rag-v2.0.0-backend-integrated
```

Option pour relier un run MLflow existant de Hajar :
```bash
python mlops/run_pipeline.py --step all --mlflow-run-id <RUN_ID>
```

## Compatibilité
- Zéro modification sur `src/rag/`.
- Zéro conflit avec `mlflow.db`, `mlruns/` ou `mlartifacts/`.
- Les PDF officiels NARSA restent dans `data/raw/` (ignoré par Git).
