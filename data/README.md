# Données
- `raw/` : sources originales autorisées.
- `interim/` : données extraites et nettoyées.
- `processed/` : FAQ structurée prête pour l'indexation.
- `external/` : ressources externes avec licence vérifiée.

Ne pas déposer de données personnelles ou confidentielles ici.

`python -m rag.ingestion.run` génère une extraction
texte et un fichier JSON de blocs pour chacun des PDF de `raw/`. Les fichiers
sont écrits dans `interim/`. Chaque bloc JSON contient le nom du document,
son texte, les pages de début et de fin (à partir de 1) et la section lorsque
son titre a été reconnu.

Pour vérifier une extraction sans écraser les sorties existantes :

```powershell
python -m rag.ingestion.run --output-dir "$env:TEMP/narsa-extraction" "data/raw/Contrôle technique.pdf" "data/raw/Homologation des véhicules.pdf"
```

La commande historique `python -m narsa_chatbot.knowledge_base.pdf_extractor`
reste disponible pendant la transition.

Passe un ou plusieurs chemins PDF à la commande pour limiter l'extraction à
ces fichiers. L’extraction restitue le contenu documentaire. Toute politique
de sélection des passages indexables relève de l’étape suivante.

### Structure des blocs PDF

Sous `src/rag/`, `ingestion/` lit les PDF et orchestre les étapes,
`parsing/` détecte les structures et `structuring/` assemble les blocs et
leurs liens. `validation/` vérifie les blocs documentaires et les chunks.
`rules/` contient les tolérances génériques de mise en page. Les imports
historiques de `rag.ingestion.blocks` et `rag.ingestion.structure` restent
disponibles.

L’extraction compare le texte brut et le mode disposition de `pypdf`.
`pdfplumber` restitue les limites des cellules dont les bordures sont
visibles. Le mode disposition aide à repérer les structures sans bordures.
Les blocs conservent `document`, `document_source`, les pages, la section,
`type_contenu`, le texte et `metadata`. Les tableaux à bordures incluent les
lignes et les cellules avec leurs coordonnées dans la grille et leurs
dimensions. La première ligne est enregistrée comme en-tête possible.
Sur deux pages voisines, des bordures alignées et un en-tête répété peuvent
signaler une continuation. Les fragments gardent leur provenance respective.
L’ancien argument `--generic` est accepté pour compatibilité. Toutes les
commandes passent par le même moteur.

La commande prévient sur la sortie d’erreur et renvoie un code non nul pour
une extraction incomplète ou une structure détectée à vérifier. Les sorties
récupérables restent disponibles pour inspection. Un PDF entièrement dépourvu
de texte exploitable nécessite un OCR. L’appel Python `inspect_pdf(..., ocr=...)`
accepte un moteur externe fourni par l’appelant. Le callback reçoit le
chemin et le numéro de page à partir de 1.

Le repérage des tableaux sans bordures reste heuristique. Une région
multicolonne ambiguë garde sa disposition et reçoit un diagnostic. Les
tableaux avec bordures peuvent restituer les cellules fusionnées quand la
géométrie le permet. Les tableaux interrompus sans en-tête répété et les
mises en page où des encadrés partagent la même hauteur nécessitent une
vérification manuelle.

### Chunking pour le RAG

`rag.chunking.chunk_blocks(blocks)` reçoit les `PdfBlock` ordonnés d’un seul
document. Il renvoie des passages avec identifiants déterministes, pages,
section et références aux blocs d’origine. `metadata.sources` conserve les
métadonnées de chacun de ces blocs et son indice à partir de zéro. Pour une
identité documentaire stable d’une version à l’autre, l’appelant peut
fournir son propre `document_id`.

Par défaut, la taille cible est de 800 caractères et le chevauchement
maximal de 100 caractères s’applique aux découpes de blocs textuels longs.
Les paragraphes d’une même section peuvent rester ensemble. Les tableaux
courts restent entiers. Une grille longue est découpée en lignes complètes
avec répétition de son en-tête détecté ou candidat. La distinction est
conservée dans les métadonnées de chaque fragment. Une ligne trop longue,
un tableau dont les cellules sont fusionnées ou une région ambiguë peut
dépasser la taille cible. Dans ce cas, le passage est marqué `oversized`.
Les fragments d’un tableau multipage gardent leurs pages et les liens
de continuation éventuels issus de l’extraction.

### Recherche et réponse extractives

`rag.service.answer(question)` cherche dans les chunks des PDF de `data/raw/`.
Le classement lexical BM25 privilégie les passages qui couvrent les termes
significatifs de la question. La réponse reprend le passage avec ses pages et
son identifiant, ou renvoie un message de repli. Les PDF dont l’ingestion
signale un problème sont écartés et un avertissement indique pourquoi.

Exemple depuis la racine du dépôt, avec le paquet installé ou `PYTHONPATH=src` :

```python
from rag.service import answer

result = answer("Quel est le tarif du contrôle complémentaire pour un autocar ?")
print(result.answer, result.sources, result.confident)
```

La collection de recherche est construite en mémoire et relue lorsque les
PDF changent. Cette première version couvre les questions autonomes en
français. Les reformulations sans termes communs peuvent déclencher le repli.

#### Recherche hybride locale

Installer le groupe optionnel avec `python -m pip install -e ".[semantic]"`.
Depuis la racine et avec le paquet installé, préparer un index de vérification
dans un répertoire temporaire vide.

```powershell
$index = Join-Path $env:TEMP ("narsa-index-" + [guid]::NewGuid())
python -m rag.vectorstore.indexer --output-dir $index
$env:NARSA_CHROMA_DIR = $index
python -c "from rag.service import answer; print(answer('Quel est le prix de la contre-visite d’un autocar ?'))"
```

L’encodeur local multilingue E5 utilise une révision figée et une limite de
512 tokens, préfixes inclus. Les préfixes `passage:` et `query:` font partie de
la configuration du même modèle. Seuls les poids et le tokenizer peuvent
être téléchargés. L’encodage s’effectue localement et le texte original est
conservé dans ChromaDB. Les chunks sont validés avant écriture. Un lot qui
contient encore une unité indivisible trop longue échoue explicitement.

Avec `NARSA_CHROMA_DIR`, le service combine les rangs BM25 et cosinus.
`NARSA_MIN_COSINE` règle le seuil des passages sémantiques. Le service relit
un index existant. La commande d’indexation est explicite et répétable.
L’ajout d’un PDF conserve les entrées précédentes. Un PDF modifié exige un
nouveau répertoire d’index afin d’éviter des éditions concurrentes.
Les passages sont reproduits ou réduits à une ligne de tableau avec
ses en-têtes. Les sources gardent les pages et le `chunk_id`.

Le seuil initial est 0,80 et doit être revu sur le corpus élargi. Le script
`python tests/rag_eval/benchmark_embeddings.py` compare MiniLM et E5 sur les
questions annotées et mesure le temps d’encodage et la taille des poids.
Les extraits restent dans la langue du PDF.
