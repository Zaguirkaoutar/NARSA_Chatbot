# Rapport d'évaluation MLOps — NARSA RAG

- **Date (UTC)** : `2026-12-31T21:00:15.325806+00:00`
- **Échantillons évalués** : 8
- **Précision détection de langue** : 100.0%
- **Précision type de tour (`answer`/`clarification`/`abstention`)** : 100.0%
- **Rappel mots-clés** : 100.0%
- **Latence moyenne / p50 / p95** : 4.336 ms / 3.054 ms / 11.353 ms
- **Quality gate** : PASS

> Note : évaluation extractive sur le corpus PDF présent dans `data/raw/`. Le suivi MLflow reste géré séparément par Hajar.

| ID | Catégorie | Langue (att./dét.) | Tour (att./obt.) | Mots-clés | Latence (ms) |
|---|---|---|---|---|---|
| eval-001 | greeting | fr/fr | answer/answer | 1/1 | 0.071 |
| eval-002 | ambiguity | fr/fr | clarification/clarification | 2/2 | 2.186 |
| eval-003 | out_of_scope | fr/fr | abstention/abstention | 0/0 | 10.339 |
| eval-004 | out_of_scope | ar/ar | abstention/abstention | 0/0 | 5.836 |
| eval-005 | ambiguity | fr/fr | clarification/clarification | 2/2 | 0.255 |
| eval-006 | ambiguity | ar/ar | clarification/clarification | 1/1 | 0.176 |
| eval-007 | darija_no_corpus | darija_lat/darija_lat | abstention/abstention | 0/0 | 11.899 |
| eval-008 | darija_no_corpus | darija_ar/darija_ar | abstention/abstention | 0/0 | 3.923 |
