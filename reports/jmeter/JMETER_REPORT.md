# Rapport de performance Apache JMeter 5.6.3 — NARSA Chatbot API

Tests exécutés réellement contre l'API FastAPI (`http://127.0.0.1:8000`) connectée à PostgreSQL 17 et au moteur RAG de Hajar (mode extractif).

## Synthèse globale par scénario

| Scénario | Requêtes | Erreurs (%) | Durée (s) | Throughput (req/s) | Moy. (ms) | p50 (ms) | p95 (ms) | Max (ms) | Codes HTTP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **baseline_5u** | 80 | 0.0% (0) | 2.47 | 32.44 | 89.5 | 37.0 | 348.4 | 881.0 | 200:70, 201:10 |
| **load_20u** | 480 | 0.0% (0) | 9.4 | 51.06 | 44.8 | 32.0 | 134.0 | 318.0 | 200:420, 201:60 |
| **rampup_50u** | 800 | 0.0% (0) | 14.74 | 54.27 | 36.5 | 28.0 | 76.0 | 229.0 | 200:700, 201:100 |
| **admin_10u** | 100 | 0.0% (0) | 4.46 | 22.44 | 102.7 | 36.0 | 369.4 | 660.0 | 200:100 |

## Détail : Baseline (5 utilisateurs virtuels, ramp-up 3s, 2 boucles) (`baseline_5u`)

| Endpoint | Req. | Erreurs (%) | Min (ms) | Moy. (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `01_GET_Health` | 10 | 0.0% | 18.0 | 172.3 | 55.5 | 426.5 | 653.7 | 835.6 | 881.0 |
| `02_POST_Create_Session` | 10 | 0.0% | 28.0 | 40.5 | 37.0 | 50.9 | 59.4 | 66.3 | 68.0 |
| `03_POST_Chat_Greeting_FR` | 10 | 0.0% | 49.0 | 147.5 | 136.5 | 216.5 | 281.7 | 334.0 | 347.0 |
| `04_POST_Chat_Ambiguous_FR` | 10 | 0.0% | 78.0 | 166.2 | 138.0 | 277.8 | 348.9 | 405.8 | 420.0 |
| `05_GET_Conversation_History` | 10 | 0.0% | 21.0 | 36.2 | 25.5 | 80.0 | 80.0 | 80.0 | 80.0 |
| `06_POST_Feedback` | 10 | 0.0% | 29.0 | 35.4 | 36.0 | 40.4 | 42.2 | 43.6 | 44.0 |
| `07_GET_FAQ` | 10 | 0.0% | 19.0 | 33.0 | 29.0 | 38.1 | 65.5 | 87.5 | 93.0 |
| `08_DELETE_Conversation_Cleanup` | 10 | 0.0% | 22.0 | 85.1 | 27.5 | 154.0 | 325.0 | 461.8 | 496.0 |

## Détail : Charge (20 utilisateurs virtuels, ramp-up 10s, 3 boucles) (`load_20u`)

| Endpoint | Req. | Erreurs (%) | Min (ms) | Moy. (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `01_GET_Health` | 60 | 0.0% | 14.0 | 31.1 | 23.5 | 55.6 | 70.2 | 135.0 | 135.0 |
| `02_POST_Create_Session` | 60 | 0.0% | 21.0 | 41.1 | 35.0 | 56.1 | 77.8 | 113.1 | 129.0 |
| `03_POST_Chat_Greeting_FR` | 60 | 0.0% | 32.0 | 81.7 | 66.0 | 154.6 | 186.6 | 249.6 | 262.0 |
| `04_POST_Chat_Ambiguous_FR` | 60 | 0.0% | 33.0 | 82.4 | 62.0 | 160.8 | 181.3 | 254.9 | 318.0 |
| `05_GET_Conversation_History` | 60 | 0.0% | 17.0 | 28.6 | 25.0 | 37.3 | 47.2 | 86.0 | 109.0 |
| `06_POST_Feedback` | 60 | 0.0% | 21.0 | 35.8 | 32.5 | 46.2 | 50.2 | 101.0 | 134.0 |
| `07_GET_FAQ` | 60 | 0.0% | 15.0 | 23.4 | 22.0 | 29.1 | 33.3 | 52.6 | 55.0 |
| `08_DELETE_Conversation_Cleanup` | 60 | 0.0% | 16.0 | 34.5 | 24.0 | 41.5 | 66.9 | 203.9 | 234.0 |

## Détail : Montée en charge (50 utilisateurs virtuels, ramp-up 15s, 2 boucles) (`rampup_50u`)

| Endpoint | Req. | Erreurs (%) | Min (ms) | Moy. (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `01_GET_Health` | 100 | 0.0% | 13.0 | 27.8 | 23.0 | 43.2 | 61.0 | 146.0 | 146.0 |
| `02_POST_Create_Session` | 100 | 0.0% | 20.0 | 34.8 | 31.0 | 50.1 | 53.0 | 63.2 | 87.0 |
| `03_POST_Chat_Greeting_FR` | 100 | 0.0% | 28.0 | 60.2 | 50.0 | 89.1 | 120.3 | 205.2 | 229.0 |
| `04_POST_Chat_Ambiguous_FR` | 100 | 0.0% | 28.0 | 61.5 | 49.5 | 91.2 | 141.7 | 198.0 | 200.0 |
| `05_GET_Conversation_History` | 100 | 0.0% | 16.0 | 26.5 | 23.0 | 36.2 | 44.4 | 76.0 | 79.0 |
| `06_POST_Feedback` | 100 | 0.0% | 21.0 | 33.3 | 29.0 | 44.2 | 50.2 | 88.3 | 121.0 |
| `07_GET_FAQ` | 100 | 0.0% | 14.0 | 22.8 | 20.0 | 30.0 | 38.5 | 58.0 | 59.0 |
| `08_DELETE_Conversation_Cleanup` | 100 | 0.0% | 16.0 | 25.2 | 23.0 | 34.1 | 42.3 | 54.2 | 72.0 |

## Détail : Back-office Admin JWT (10 utilisateurs virtuels, ramp-up 5s, 2 boucles) (`admin_10u`)

| Endpoint | Req. | Erreurs (%) | Min (ms) | Moy. (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `01_POST_Admin_Login` | 20 | 0.0% | 185.0 | 351.3 | 308.0 | 558.4 | 609.7 | 649.9 | 660.0 |
| `02_GET_Admin_Stats` | 20 | 0.0% | 25.0 | 49.2 | 32.0 | 131.4 | 135.3 | 139.9 | 141.0 |
| `03_GET_Admin_Conversations` | 20 | 0.0% | 23.0 | 36.2 | 34.5 | 51.1 | 61.0 | 61.0 | 61.0 |
| `04_GET_Admin_Users` | 20 | 0.0% | 22.0 | 39.2 | 32.0 | 69.1 | 70.9 | 84.6 | 88.0 |
| `05_GET_Admin_Feedbacks` | 20 | 0.0% | 22.0 | 37.2 | 32.5 | 46.1 | 67.1 | 99.0 | 107.0 |

## Tableaux de bord HTML JMeter générés

- `baseline_5u/html_dashboard/index.html` (`baseline_5u/results.jtl`)
- `load_20u/html_dashboard/index.html` (`load_20u/results.jtl`)
- `rampup_50u/html_dashboard/index.html` (`rampup_50u/results.jtl`)
- `admin_10u/html_dashboard/index.html` (`admin_10u/results.jtl`)

## Analyse des performances et recommandations

- Les requêtes sont exécutées de bout en bout avec persistance PostgreSQL réelle.
- En cas de montée en charge supérieure (100+ utilisateurs simultanés) ou d'activation des embeddings denses/LLM, envisager un pool de connexions `psycopg_pool.ConnectionPool`, plusieurs workers Uvicorn/Gunicorn et un cache/rate-limiter partagé (Redis).


## Optimisation réelle identifiée grâce à JMeter : Pool de connexions PostgreSQL

Le premier passage JMeter avait révélé un goulot d'étranglement critique : chaque requête SQL ouvrait une nouvelle connexion TCP PostgreSQL, saturant le serveur à 50 utilisateurs virtuels (29 % de timeouts `SocketTimeoutException` à 15 s).

Après ajout d'un pool thread-safe (`_SimpleConnectionPool` dans `src/narsa_chatbot/db/database.py`, `max_size=20`, réutilisation LIFO et fermeture propre au shutdown FastAPI) :

| Scénario | Moy. avant (ms) | Moy. après (ms) | Throughput avant (req/s) | Throughput après (req/s) | Erreurs avant | Erreurs après |
|---|---:|---:|---:|---:|---:|---:|
| **baseline_5u** | 959.1 | **89.5** | 4.43 | **32.44** | 0.0% | **0.0%** |
| **load_20u** | 3560.0 | **44.8** | 5.04 | **51.06** | 0.0% | **0.0%** |
| **rampup_50u** | 8649.4 | **36.5** | 5.38 | **54.27** | 29.0% | **0.0%** |

## Validation complémentaire exécutée le 2026-12-31

JMeter 5.6.3 a exécuté le plan API contre Uvicorn et PostgreSQL réels sur un port local éphémère : 20 utilisateurs, ramp-up de 10 s, 3 boucles. Le rate limit a été réglé à 10 000 requêtes/minute uniquement pour ce processus de test afin de mesurer la capacité de l'API sans déclencher la limite applicative normale.

| Requêtes | Erreurs | Codes HTTP | Durée (s) | Throughput (req/s) | Moy. (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 480 | 0 (0 %) | 200: 420, 201: 60 | 9.58 | 50.13 | 38.7 | 12.0 | 146.3 | 351.2 | 893 |

| Endpoint | Requêtes | Erreurs | Moy. (ms) | p95 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|
| Health | 60 | 0 | 44.9 | 91.3 | 893 |
| Création de session | 60 | 0 | 34.2 | 76.4 | 550 |
| Chat (salutation) | 60 | 0 | 84.6 | 180.1 | 305 |
| Chat (clarification) | 60 | 0 | 82.8 | 218.4 | 293 |
| Historique | 60 | 0 | 21.1 | 57.9 | 367 |
| Feedback | 60 | 0 | 18.2 | 26.7 | 347 |
| FAQ | 60 | 0 | 10.8 | 20.3 | 39 |
| Suppression conversation | 60 | 0 | 12.6 | 22.1 | 43 |

Les échantillons bruts sont dans [`validation_20261231/results.jtl`](validation_20261231/results.jtl).
