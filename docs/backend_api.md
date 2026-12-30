# Backend API, Base de données, Back-office et Intégration — NARSA AI Assistant

Responsable : **Kaoutar**

## 1. Architecture backend

```text
src/narsa_chatbot/
├── config.py                 # Configuration centralisée (.env)
├── api/
│   ├── main.py               # App FastAPI, lifespan, CORS, sécurité, logs, erreurs
│   ├── routes.py             # API publique (sessions, chat, historique, feedback, FAQ)
│   ├── auth_routes.py        # Authentification JWT (register, login, me, mes conversations)
│   ├── admin_routes.py       # API back-office protégée (admin / supervisor)
│   └── schemas.py            # Schémas Pydantic v2 et validation stricte
├── db/
│   ├── schema.sql            # DDL PostgreSQL idempotent (préserve les tables existantes)
│   ├── database.py           # Connexions transactionnelles psycopg + healthcheck
│   ├── models.py             # Dataclasses métier
│   ├── repository.py         # CRUD paramétré, filtres, pagination, statistiques
│   └── seed.py               # Initialisation sécurisée du compte admin via .env
├── security/
│   ├── auth.py               # Hachage scrypt + JWT HS256 + dépendances RBAC
│   ├── privacy.py            # Consentement + masquage PII (email, téléphone, CNIE, carte)
│   └── rate_limit.py         # Rate limiter sliding-window
└── services/
    ├── rag_adapter.py        # Adaptateur vers le moteur RAG de Hajar (src/rag/) sans le modifier
    ├── session_service.py    # Cycle de vie et expiration des sessions
    ├── chat_service.py       # Orchestration chat + persistance multi-tours
    └── admin_service.py      # Supervision et journal d'audit
```

## 2. Schéma PostgreSQL

Système conservé : **PostgreSQL** (`psycopg[binary]>=3.2`, variable `DATABASE_URL`).

Tables gérées de manière idempotente dans `src/narsa_chatbot/db/schema.sql` :
- `users` : comptes (`user`, `supervisor`, `admin`), consentement, statut actif.
- `user_sessions` : suivi des sessions (`active`, `expired`, `closed`), TTL et activité.
- `conversations` *(existante, enrichie sans perte de données)* : lien utilisateur optionnel, titre, statut, expiration, état de clarification JSONB.
- `messages` *(existante, enrichie sans perte de données)* : `sender`, contenu, langue, confiance, sources JSONB, latence `response_time_ms`, mode moteur, statut.
- `feedbacks` *(existante, enrichie sans perte de données)* : note 1–5, commentaire, sentiment, lien message/utilisateur optionnel.
- `faq_entries` : base FAQ administrable et validable.
- `audit_logs` : traçabilité des actions d'administration sans données personnelles sensibles.

## 3. Endpoints API

### Publics
| Méthode | Route | Description |
|---|---|---|
| `GET` | `/` | Métadonnées API |
| `GET` | `/health` | Statut API, PostgreSQL et moteur RAG |
| `POST` | `/sessions` | Créer une session suivie avec expiration |
| `GET` | `/sessions/{session_id}` | Consulter le statut d'une session |
| `DELETE` | `/sessions/{session_id}` | Clôturer une session |
| `POST` | `/chat` | Envoyer un message au moteur RAG et persister l'échange |
| `GET` | `/conversations/{session_id}/history` | Historique ordonné des messages |
| `DELETE` | `/conversations/{session_id}` | Suppression d'une conversation (droit à l'effacement) |
| `POST` | `/feedback` | Enregistrer une note (1–5) et un commentaire |
| `GET` | `/faq` | Liste publique des FAQ validées et actives |

### Authentification
| Méthode | Route | Description |
|---|---|---|
| `POST` | `/auth/register` | Création d'un compte usager (`role=user`) |
| `POST` | `/auth/login` | Connexion et émission d'un jeton JWT Bearer |
| `GET` | `/auth/me` | Profil de l'utilisateur connecté |
| `GET` | `/auth/conversations` | Conversations de l'utilisateur connecté |

### Back-office Admin (protégés JWT + RBAC)
| Méthode | Route | Rôle requis | Description |
|---|---|---|---|
| `GET` | `/admin/api/stats` | `admin` / `supervisor` | KPIs, langues, notes, latence, activité 14j |
| `GET` | `/admin/api/users` | `admin` / `supervisor` | Liste paginée et recherche utilisateurs |
| `PATCH` | `/admin/api/users/{user_id}` | `admin` | Activation/désactivation et changement de rôle |
| `GET` | `/admin/api/conversations` | `admin` / `supervisor` | Conversations paginées et filtrables |
| `GET` | `/admin/api/conversations/{session_id}` | `admin` / `supervisor` | Détail complet (messages + feedbacks) |
| `DELETE` | `/admin/api/conversations/{session_id}` | `admin` | Suppression auditée |
| `GET` | `/admin/api/feedbacks` | `admin` / `supervisor` | Liste des feedbacks filtrable par note |
| `GET` | `/admin/api/faq` | `admin` / `supervisor` | Toutes les entrées FAQ |
| `POST` | `/admin/api/faq` | `admin` | Créer une entrée FAQ |
| `PUT` | `/admin/api/faq/{faq_id}` | `admin` | Modifier / valider une FAQ |
| `DELETE` | `/admin/api/faq/{faq_id}` | `admin` | Supprimer une FAQ |
| `GET` | `/admin/api/audit-logs` | `admin` / `supervisor` | Journal d'audit |
| `GET` | `/admin/api/export/conversations` | `admin` | Export CSV anonymisé (audité) |

## 4. Intégration du moteur IA de Hajar

- Le module `src/rag/` n'est **pas modifié**.
- `rag_adapter.py` appelle `rag.service.answer_turn(question, state)` et `rag.retrieval.query.detect_query_language`.
- L'état de clarification `ClarificationState` est sérialisé en JSONB dans PostgreSQL pour garantir la continuité multi-tours même après redémarrage du serveur.
- Timeout, fallback extractif et capture des erreurs sans fuite de trace interne.

## 5. Back-office React (séparé du frontend chatbot de Nawal)

Accessible via `frontend/admin.html` (`http://localhost:5173/admin.html` sous Vite).
Les fichiers de Nawal (`App.jsx`, `ChatBox.jsx`, `FaqSection.jsx`, `FeedbackBox.jsx`, `services/api.js`, `App.css`, `index.html`, `main.jsx`) restent intacts.

## 6. Démarrage

```bash
# Backend
uvicorn narsa_chatbot.api.main:app --reload

# Initialisation schéma + admin (variables dans .env)
python -m narsa_chatbot.db.seed

# Tests + couverture
pytest --cov=src/narsa_chatbot --cov-report=term-missing

# Pipeline MLOps complémentaire (sans toucher au MLflow de Hajar)
python mlops/run_pipeline.py --step all
```
