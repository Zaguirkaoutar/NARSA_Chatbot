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

Le schéma est appliqué de façon idempotente au démarrage; aucun gestionnaire de migrations versionnées (par exemple Alembic) n'est configuré. La base PostgreSQL elle-même doit déjà exister.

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

Les JWT sont des jetons d'accès sans état : aucune route de logout, de refresh ou de révocation côté serveur n'est implémentée. Le client doit supprimer son jeton; celui-ci expire selon `ADMIN_JWT_EXPIRE_MINUTES`.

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

### Windows PowerShell avec PostgreSQL local

Depuis la racine du dépôt, créer `.env` depuis le modèle, remplir les secrets vides et configurer `DATABASE_URL`. PostgreSQL doit tourner et la base nommée dans `DATABASE_URL` doit déjà exister.

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m narsa_chatbot.db.seed
python -m uvicorn narsa_chatbot.api.main:app --reload
```

Dans un autre terminal PowerShell, lancer le frontend :

```powershell
Set-Location frontend
npm install
npm run dev
```

Puis ouvrir `http://localhost:5173/` (chat) ou `http://localhost:5173/admin.html` (back-office). Le frontend utilise l'API à `http://127.0.0.1:8000` par défaut; `VITE_API_BASE_URL` permet de la remplacer.

Le rate limiter est en mémoire et s'applique par processus; pour plusieurs workers ou réplicas, il ne constitue pas une limite globale.

Commandes de validation depuis la racine :

```powershell
python -m pytest
python mlops/run_pipeline.py --step eval
```

## 7. Déploiement

`Dockerfile` et `docker-compose.yml` lancent PostgreSQL 17 et l'API. L'image contient les PDF de `data/raw/`, tourne avec un utilisateur non privilégié et attend que PostgreSQL soit prêt. Les ports Docker sont limités à la machine locale. Compose exige `POSTGRES_PASSWORD`, `ADMIN_JWT_SECRET` et `ADMIN_PASSWORD`; aucune valeur secrète par défaut n'est utilisée. `POSTGRES_PASSWORD` est incorporé dans l'URI PostgreSQL : choisissez un secret URL-safe (par exemple généré avec `secrets.token_urlsafe`).

```bash
# Depuis la racine du dépôt, créer .env à partir du modèle puis remplir les secrets vides.
Copy-Item .env.example .env
docker compose up --build
```

Générez des secrets pour `.env` sous PowerShell avec :

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

L'API écoute alors sur http://127.0.0.1:8000. Le schéma est appliqué au démarrage par `init_db()` et le corpus est préchargé avant d'accepter les requêtes. Vérifiez `http://127.0.0.1:8000/health`; `docker compose down` conserve le volume PostgreSQL, tandis que `docker compose down -v` le supprime.
