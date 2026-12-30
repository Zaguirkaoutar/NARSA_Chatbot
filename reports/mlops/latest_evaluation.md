# Rapport d'évaluation MLOps — NARSA RAG

- **Date (UTC)** : `2026-12-30T21:43:47.078458+00:00`
- **Échantillons évalués** : 8
- **Précision détection de langue** : 100.0%
- **Précision type de tour (`answer`/`clarification`/`abstention`)** : 100.0%
- **Rappel mots-clés** : 100.0%
- **Latence moyenne / p50 / p95** : 0.789 ms / 0.625 ms / 2.165 ms
- **Quality gate** : PASS

> Note : exécuté en mode extractif sans PDF dans `data/raw/`. Le suivi MLflow reste géré séparément par Hajar.

| ID | Catégorie | Langue (att./dét.) | Tour (att./obt.) | Mots-clés | Latence (ms) |
|---|---|---|---|---|---|
| eval-001 | greeting | fr/fr | answer/answer | 1/1 | 0.082 |
| eval-002 | ambiguity | fr/fr | clarification/clarification | 2/2 | 2.545 |
| eval-003 | out_of_scope | fr/fr | abstention/abstention | 0/0 | 1.458 |
| eval-004 | out_of_scope | ar/ar | abstention/abstention | 0/0 | 0.757 |
| eval-005 | ambiguity | fr/fr | clarification/clarification | 2/2 | 0.12 |
| eval-006 | ambiguity | ar/ar | clarification/clarification | 1/1 | 0.102 |
| eval-007 | darija_no_corpus | darija_lat/darija_lat | abstention/abstention | 0/0 | 0.616 |
| eval-008 | darija_no_corpus | darija_ar/darija_ar | abstention/abstention | 0/0 | 0.635 |
