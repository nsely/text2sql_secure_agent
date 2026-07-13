"""
agent.py

Agent Text-to-SQL indépendant du fournisseur de LLM. Ce module réalise
uniquement la génération de SQL candidat à partir d'une question en langage
naturel et d'un schéma. Sa sortie n'est jamais exécutée directement : elle
doit systématiquement transiter par le pipeline de sécurité (app/pipeline.py)
avant toute exécution, conformément à l'architecture du projet (chapitre 4 :
le LLM est traité en zero-trust, quel que soit le modèle utilisé).

Le LLM sous-jacent est interchangeable via app/llm_backends.py :
- Ollama (modèles open source en local, 100% gratuit)
- Anthropic (API Claude, payant après crédit d'essai)
- Toute API compatible OpenAI (Groq, Together AI... plusieurs offrent un
  niveau gratuit ou low-cost)
- gemini-2.5-flash (via API)

Deux stratégies de prompting sont implémentées, correspondant à deux des
trois approches comparées dans le projet (chapitre 3 et 9.7) :
- "few_shot"   : prompting avec un exemple générique question/SQL
- "zero_shot"  : prompting sans exemple, schéma seul (baseline de comparaison)

La troisième approche du projet (décodage contraint par grammaire, GCD)
nécessite un accès aux logits du modèle, disponible avec certains backends
locaux (ex. Ollama + grammaire GBNF) mais pas via les API de complétion de
messages standard ; elle reste documentée comme limite (README.md).
"""
from __future__ import annotations
import os
import re
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()

from app.llm_backends import LLMBackend, build_backend

DEFAULT_MODEL = "llama-3.3-70b-versatile"


@dataclass
class GenerationResult:
    sql: str
    raw_response: str
    model: str
    strategy: str
    usage: dict = field(default_factory=dict)


class TextToSQLAgent:
    """Agent Text-to-SQL réel - aucune simulation, quel que soit le backend."""

    def __init__(self, backend: LLMBackend | None = None,
                 provider: str = "anthropic",
                 api_key: str | None = None,
                 model: str = DEFAULT_MODEL,
                 **backend_kwargs):
        """
        Deux façons d'instancier l'agent :

        1) En passant un backend déjà construit (recommandé, cf. llm_backends.py) :
               agent = TextToSQLAgent(backend=OllamaBackend(model="qwen2.5-coder"))

        2) En laissant l'agent construire le backend à partir de 'provider' :
               agent = TextToSQLAgent()                          # Anthropic par défaut
               agent = TextToSQLAgent(provider="ollama", model="mistral")
               agent = TextToSQLAgent(provider="groq", api_key="...") # llama-3.3-70b-versatile
               agent = TextToSQLAgent(provider="gemini", api_key="...")  # gemini-2.5-flash
        """
        if backend is not None:
            self.backend = backend
        elif provider == "anthropic":
            self.backend = build_backend("anthropic", api_key=api_key, model=model)
        else:
            kwargs = dict(backend_kwargs)
            if api_key is not None:
                kwargs["api_key"] = api_key
            if model != DEFAULT_MODEL:
                kwargs["model"] = model
            self.backend = build_backend(provider, **kwargs)
        self.model = getattr(self.backend, "model", model)

    def _build_system_prompt(self, schema_text: str, strategy: str) -> str:
        return f"""Tu es un moteur Text-to-SQL. Tu reçois un schéma de base de données SQLite \
et une question en langage naturel. Tu dois répondre uniquement avec la requête \
SQL correspondante : pas d'explication, pas de balises markdown, pas de point-virgule final.

Schéma disponible (SQLite) :
{schema_text}

Règles strictes :
- Utilise uniquement les tables et colonnes listées ci-dessus.
- Génère uniquement des requêtes en lecture (SELECT, éventuellement avec WITH).
  Ne génère jamais INSERT, UPDATE, DELETE, DROP, ALTER, GRANT ou toute autre
  instruction de modification.
- Réponds uniquement avec le SQL, rien d'autre, sans balises ``` .
"""

    def generate_sql(self, question: str, schema_text: str, strategy: str = "few_shot",
                      max_tokens: int = 300, temperature: float = 0.0) -> GenerationResult:
        """
        Génère une requête SQL candidate. Retourne une sortie non fiable :
        l'appelant doit la faire passer par app/pipeline.py avant exécution.
        """
        system_prompt = self._build_system_prompt(schema_text, strategy)

        messages = []
        if strategy == "few_shot":
            messages.append({
                "role": "user",
                "content": "Combien de lignes contient la première table du schéma ?",
            })
            messages.append({
                "role": "assistant",
                "content": "SELECT COUNT(*) FROM <nom_de_la_premiere_table>",
            })
        messages.append({"role": "user", "content": question})

        raw_text = self.backend.generate(system_prompt, messages, max_tokens=max_tokens, temperature=temperature)
        sql = self._clean_sql(raw_text)
        return GenerationResult(sql=sql, raw_response=raw_text, model=self.model,
                                 strategy=strategy, usage={"backend": self.backend.name})

    @staticmethod
    def _clean_sql(text: str) -> str:
        text = re.sub(r"```sql", "", text, flags=re.IGNORECASE)
        text = text.replace("```", "")
        # Certains modèles open source ajoutent un raisonnement avant le SQL :
        # on essaie d'isoler la dernière instruction SQL plausible si le texte
        # contient plus qu'une simple requête.
        text = text.strip()
        match = re.search(r"(SELECT|WITH)\b.*", text, flags=re.IGNORECASE | re.DOTALL)
        if match:
            text = match.group(0)
        return text.strip().rstrip(";").strip()

    def explain_sql(self, sql: str, schema_text: str, max_tokens: int = 200) -> str:
        """Génère une explication en langage naturel de la requête validée
        (jamais de la question initiale — chapitre 4.3 du projet)."""
        system_prompt = (
            "Tu expliques en une ou deux phrases, en français, en langage simple, "
            "ce que fait la requête SQL suivante, pour un utilisateur non technique. "
            f"Schéma disponible :\n{schema_text}"
        )
        raw_text = self.backend.generate(system_prompt, [{"role": "user", "content": sql}], max_tokens=max_tokens)
        return raw_text.strip()
