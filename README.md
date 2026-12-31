# NARSA Intelligent Chatbot (NARSA_Chatbot)

Squelette de projet inspiré de Cookiecutter Data Science et adapté au CPS N°29/NARSA/2026.

## Fonctionnalités ciblées selon le CPS
- Base de connaissances et FAQ questions/réponses.
- NLP/NLU et détection des intentions.
- Français, arabe classique et darija marocaine (amazighe en option).
- Interaction texte/voix : STT et TTS.
- Supervision, administration, satisfaction et analytics.
- Analyse des sentiments et transfert éventuel vers un agent humain.
- Sécurité et protection des données personnelles.

## Installation sous Windows (VS Code)
```powershell
Copy-Item .env.example .env
# Remplir DATABASE_URL, POSTGRES_PASSWORD, ADMIN_JWT_SECRET et ADMIN_PASSWORD.
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m narsa_chatbot.db.seed
python -m uvicorn narsa_chatbot.api.main:app --reload
```
Puis ouvrir http://127.0.0.1:8000/docs

PostgreSQL doit être démarré et la base indiquée par `DATABASE_URL` doit exister avant le seed. Pour démarrer aussi PostgreSQL avec Docker, voir [docs/backend_api.md](docs/backend_api.md).

## Dossiers
- `data/`: données brutes, intermédiaires et préparées.
- `notebooks/`: exploration et expérimentations.
- `src/narsa_chatbot/`: code Python organisé par modules.
- `models/`: modèles entraînés.
- `tests/`: tests automatisés.
- `docs/`: cadrage, architecture, sécurité et tests.
- `reports/`: résultats et analyses.

**Périmètre actuel :** le dépôt inclut une API FastAPI, une persistance PostgreSQL, l'authentification JWT/RBAC, un back-office, et un adaptateur vers le moteur RAG de Hajar. Le frontend conversationnel de Nawal reste dans `frontend/`. Les fonctions STT/TTS et d'autres objectifs CPS ne sont pas déclarés implémentés par ce périmètre. Les réponses doivent être vérifiées à partir de sources officielles NARSA; ne pas ajouter de données personnelles réelles.

Voir [docs/backend_api.md](docs/backend_api.md) pour les endpoints, la configuration, Docker, le fonctionnement du RAG et les tests.

## Organisation de l'équipe
- **Nawal (Frontend React)** : `frontend/` — interface conversationnelle, affichage des messages, FAQ interactive et feedback utilisateur.
- **Hajar (IA & NLP)** : `src/narsa_chatbot/ai/`, `src/narsa_chatbot/nlp/`, `src/narsa_chatbot/knowledge_base/` — prétraitement, détection de langue, classification d'intentions, extraction d'entités, sélection de réponses et évaluation.
- **Kaoutar (Backend FastAPI)** : `src/narsa_chatbot/api/`, `src/narsa_chatbot/services/`, `src/narsa_chatbot/db/`, `src/narsa_chatbot/security/` — API FastAPI, routes, base de données, services backend et intégration du moteur RAG.
- **Données communes** : `data/faq/` et `data/dataset/`.
