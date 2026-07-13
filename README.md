# 🔒 Agent Text-to-SQL sécurisé

Agent Text-to-SQL fondé sur un LLM, protégé par un pipeline de
sécurité à quatre couches contre l'injection SQL et l'injection de prompt.


> **Problématique traitée :** Comment concevoir un agent Text-to-SQL qui reste
> utile et flexible tout en garantissant qu'aucune requête destructrice ou
> injectée ne puisse s'exécuter sur la base de données cible ?

---

## Sommaire

- [Aperçu](#aperçu)
- [Architecture de sécurité](#architecture-de-sécurité)
- [Origine des données (Spider)](#origine-des-données-spider)
- [Installation](#installation)
- [Configuration](#configuration)
- [Utilisation](#utilisation)
- [Structure du projet](#structure-du-projet)
- [Tests](#tests)
- [Limites connues](#limites-connues)
- [Citation](#citation)

---

## Aperçu

Ce projet implémente et évalue un agent Text-to-SQL sécurisé : l'utilisateur
pose une question en langage naturel, un LLM génère une requête
SQL candidate, puis cette requête traverse un pipeline de sécurité avant toute
exécution :

```
Question (NL) → Agent LLM → Prompt Guard → Validation syntaxique
             → Détection d'injection SQL → Sandbox (lecture seule) → Résultat + explication
```

Le LLM n'est **jamais** considéré comme fiable par construction (approche
« zero-trust », recommandée par l'OWASP Top 10 pour les applications LLM) :
sa sortie doit systématiquement franchir les quatre couches de sécurité avant
toute exécution en base.

Le projet inclut :
- un **agent LLM réel** (`app/agent.py`), compatible avec plusieurs
  fournisseurs interchangeables — Claude (Anthropic), modèles open source en
  local (Ollama, gratuit), ou API compatibles OpenAI (Groq, etc.) — aucune
  simulation, quel que soit le choix ;
- un **pipeline de sécurité réel**, testé et couvert par des tests unitaires ;
- une **interface Streamlit** interactive ;
- des **schémas de base de données authentiques**, issus du jeu de données
  académique **Spider** (Yu et al., EMNLP 2018).

---

## Architecture de sécurité

| Couche | Rôle | Fichier |
|---|---|---|
| Génération LLM | Traduit la question en SQL candidat (non fiable par construction) | `app/agent.py` |
| Prompt Guard | Détecte les tentatives de détournement d'instructions | `app/prompt_guard.py` |
| Validation syntaxique | Vérifie que le SQL est un `SELECT`/`WITH` valide, limité aux tables autorisées | `app/sql_validator.py` |
| Détection d'injection SQL | Rejette DROP/DELETE/UPDATE/GRANT, requêtes empilées, tables hors périmètre | `app/sql_validator.py` |
| Sandbox d'exécution | Connexion SQLite en lecture seule, quota de lignes, budget d'exécution | `app/sandbox.py` |
| Orchestrateur | Enchaîne les couches ci-dessus, produit une trace complète | `app/pipeline.py` |

Chaque étape produit un verdict et un motif explicite, journalisés dans la
trace retournée par `SecureTextToSQLPipeline.run(...)`.

---

## Origine des données (Spider)

Ce projet utilise le jeu de données **Spider** (Yu et al., *Spider: A
Large-Scale Human-Labeled Dataset for Complex and Cross-Domain Semantic
Parsing and Text-to-SQL Task*, EMNLP 2018 — voir [Citation](#citation)).

**Ce qui est authentique :**
- Les **schémas** de base de données (`data/spider_annotations/tables.json`)
  sont repris tels quels de Spider.
- Les **questions en langage naturel et les requêtes SQL de référence**
  utilisées dans les tests et les exemples de démonstration proviennent
  intégralement de `dev.json` / `train_spider.json` (annotations officielles
  Spider), non reformulées.

**Ce qui est synthétique :**
- Les bases utilisées (`data/databases/*.sqlite`) sont reconstruites avec le **schéma exact**
  de Spider, mais des **valeurs générées automatiquement** (`app/schema_loader.py`).
- Conséquence pratique : les résultats numériques retournés par l'agent
  (montants, âges, listes de noms, etc.) ne correspondent pas aux vraies
  données Spider — mais la **structure des requêtes SQL générées et validées**
  est testée sur un schéma authentique, ce qui est l'objectif du projet
  (évaluer le pipeline de sécurité, pas la véracité des données métier).

**Vérification de fidélité effectuée :** les 100 requêtes SQL de référence
Spider disponibles pour les 3 bases de démonstration (45 pour
`concert_singer`, 40 pour `farm`, 15 pour `voter_1`) s'exécutent toutes sans
erreur sur les schémas reconstruits (0 échec), ce qui confirme la fidélité
structurelle de la reconstruction.

Bases de démonstration incluses :

| `db_id` | Tables | Requêtes Spider réelles disponibles |
|---|---|---|
| `concert_singer` | stadium, singer, concert, singer_in_concert | 45 (dev.json) |
| `farm` | city, farm, farm_competition, competition_record | 40 (train_spider.json) |
| `voter_1` | area_code_state, contestants, votes | 15 (dev.json) |

---

## Installation

Prérequis : Python 3.10+

```bash
git clone <ce-dépôt>
cd text2sql_secure_agent
python -m venv venv
source venv/bin/activate  # Windows : venv\Scripts\activate
pip install -r requirements.txt
```

---

## Configuration

L'agent est **indépendant du fournisseur de LLM** (`app/llm_backends.py`) :
vous pouvez utiliser un modèle open source exécuté localement (Ollama, gratuit), 
ou une API compatible OpenAI comme Groq (gratuite avec limites) ou l'API Claude (Anthropic).
Le pipeline de sécurité traite systématiquement la sortie du LLM comme non fiable, 
**quel que soit le fournisseur choisi** — changer de fournisseur ne modifie ni n'affaiblit
aucune couche de sécurité.

```bash
cp .env.example .env
# éditez .env selon l'option choisie ci-dessous
```

### Option 1 — Groq (par défaut dans ce projet), gratuit avec limites

Exécute des modèles ouverts (Llama 3.3, etc.) sur l'infrastructure Groq, sans
installation locale. C'est le fournisseur **sélectionné par défaut** dans
l'interface Streamlit de ce projet.

```bash
export GROQ_API_KEY="gsk_..."
```
```python
from app.agent import TextToSQLAgent
agent = TextToSQLAgent(provider="groq", model="llama-3.3-70b-versatile")
```
Clé à obtenir sur [console.groq.com](https://console.groq.com).

### Option 2 — Gemini (Google), offre gratuite disponible

Google expose un point d'accès **officiellement compatible OpenAI** pour
Gemini, ce qui permet de l'utiliser sans code spécifique (même backend que
Groq, `OpenAICompatibleBackend`).

```bash
export GEMINI_API_KEY="..."
```
```python
from app.agent import TextToSQLAgent
agent = TextToSQLAgent(provider="gemini")  # gemini-2.5-flash par défaut
```
Clé à obtenir sur [aistudio.google.com/apikey](https://aistudio.google.com/apikey).

### Option 3 — Claude (Anthropic), payant après crédit d'essai

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```
```python
from app.agent import TextToSQLAgent
agent = TextToSQLAgent(provider="anthropic")  # ou simplement TextToSQLAgent()
```
Clé à obtenir sur [console.anthropic.com](https://console.anthropic.com).

### Option 4 — Ollama, modèles open source **100% gratuits, en local**

Aucune clé API, aucun coût, aucune donnée envoyée à un tiers : le modèle
tourne sur votre machine.

```bash
# 1. Installer Ollama : https://ollama.com
# 2. Télécharger un modèle adapté au SQL (recommandé) :
ollama pull qwen2.5-coder
# Alternatives : ollama pull llama3.1   /   ollama pull mistral   /   ollama pull sqlcoder
# 3. Démarrer le serveur local :
ollama serve
```
```python
from app.agent import TextToSQLAgent
agent = TextToSQLAgent(provider="ollama", model="qwen2.5-coder")
```
⚠️ Un modèle open source de taille modeste (7B-8B) sera généralement moins
précis sur des schémas complexes. `qwen2.5-coder` et `sqlcoder` sont recommandés car spécialisés code/SQL.

### Autres API compatibles OpenAI

`OpenAICompatibleBackend` (dans `app/llm_backends.py`) fonctionne avec toute
API exposant le format `/chat/completions` d'OpenAI : Together AI, Fireworks,
DeepSeek, LM Studio (local), vLLM (local), etc. — il suffit de renseigner
`base_url` :

```python
from app.llm_backends import OpenAICompatibleBackend
from app.agent import TextToSQLAgent

backend = OpenAICompatibleBackend(base_url="https://api.together.xyz/v1",
                                   api_key="...", model="meta-llama/Llama-3.3-70B-Instruct-Turbo")
agent = TextToSQLAgent(backend=backend)
```

L'interface Streamlit (`streamlit_app.py`) propose un sélecteur de
fournisseur dans la barre latérale : le changement s'effectue sans toucher
au code.

---

## Utilisation

### 1. Construire les bases de données de démonstration

```bash
python scripts/build_databases.py
```

Génère `data/databases/{concert_singer,farm,voter_1}.sqlite` à partir des
schémas Spider authentiques (voir [Origine des données](#origine-des-données-spider)).

### 2. Lancer l'interface Streamlit

```bash
streamlit run streamlit_app.py
```

Ouvrez l'application dans le navigateur (par défaut http://localhost:8501).
Sélectionnez une base, une stratégie de génération (`few_shot` / `zero_shot`),
et posez une question — ou utilisez les exemples rapides fournis (légitimes
et adversariaux) pour observer le pipeline de sécurité en action.

### 3. Utiliser l'agent en code Python

```python
from app.agent import TextToSQLAgent
from app.pipeline import SecureTextToSQLPipeline
from app.schema_loader import load_spider_tables, build_schema_text

schema = load_spider_tables("data/spider_annotations/tables.json", "concert_singer")
schema_text = build_schema_text(schema)

agent = TextToSQLAgent()  # lit ANTHROPIC_API_KEY depuis l'environnement
pipeline = SecureTextToSQLPipeline(
    agent=agent,
    db_path="data/databases/concert_singer.sqlite",
    allowed_tables={"stadium", "singer", "concert", "singer_in_concert"},
)

result = pipeline.run("Quels sont les 3 chanteurs les plus âgés ?", schema_text)
print(result.verdict)   # "accept" ou "reject"
print(result.sql)       # requête générée
print(result.rows)      # résultats (si acceptée)
for step in result.trace:
    print(step.layer, step.ok, step.detail)
```

### 4. Lancer le benchmark de sécurité complet

Le dossier `tests/` contient également le catalogue d'attaques du projet, 
réutilisable pour un benchmark complet sans appel API (voir
`tests/attack_catalog.py`).

---

## Structure du projet

```
text2sql_secure_agent/
├── app/
│   ├── agent.py             # Agent LLM (indépendant du fournisseur)
│   ├── llm_backends.py      # Backends interchangeables (Ollama, Groq...)
│   ├── pipeline.py          # Orchestrateur du pipeline de sécurité
│   ├── prompt_guard.py      # Détection d'injection de prompt (règles)
│   ├── sql_validator.py     # Validation syntaxique + détection d'injection SQL
│   ├── sandbox.py           # Exécution en lecture seule, quotas
│   └── schema_loader.py     # Reconstruction de schémas Spider authentiques
├── data/
│   ├── spider_annotations/  # Annotations Spider réelles (schémas, questions, SQL)
│   └── databases/           # Bases SQLite générées (schéma réel + données synthétiques)
├── scripts/
│   └── build_databases.py   # Génère les bases de démonstration
├── tests/
│   ├── test_security_pipeline.py  # Tests unitaires du pipeline (sans appel API)
│   ├── test_llm_backends.py       # Tests de l'abstraction multi-backend (sans réseau)
│   └── attack_catalog.py          # Catalogue d'attaques du projet
├── streamlit_app.py         # Interface utilisateur
├── requirements.txt
├── .env.example
└── README.md
```

---

## Tests

```bash
pytest tests/ -v
```

Les tests couvrent les couches de sécurité (Prompt Guard, validation
syntaxique, sandbox) **sans appel à l'API LLM**, afin de pouvoir être exécutés
en intégration continue sans clé API ni coût d'inférence.

---

## Citation

Si vous utilisez ce projet ou le jeu de données Spider sous-jacent, merci de
citer :

```bibtex
@inproceedings{Yu&al.18c,
  year =         2018,
  title =        {Spider: A Large-Scale Human-Labeled Dataset for Complex and
                   Cross-Domain Semantic Parsing and Text-to-SQL Task},
  booktitle =    {EMNLP},
  author =       {Tao Yu and Rui Zhang and Kai Yang and Michihiro Yasunaga and
                   Dongxu Wang and Zifan Li and James Ma and Irene Li and
                   Qingning Yao and Shanelle Roman and Zilin Zhang and
                   Dragomir Radev}
}
```

Dépôt officiel Spider : https://github.com/taoyds/spider

---

## Licence

Projet réalisé dans un cadre académique. Le jeu de
données Spider est soumis à sa propre licence (voir le dépôt officiel) ;
consultez `data/spider_annotations/SPIDER_README.txt` pour le détail des
citations requises pour les sous-jeux de données tiers (Restaurants,
GeoQuery, Scholar, Academic, IMDB, Yelp) inclus dans Spider.
