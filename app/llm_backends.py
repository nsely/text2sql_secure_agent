"""
llm_backends.py

Couche d'abstraction permettant de remplacer le LLM utilisé par l'agent
Text-to-SQL sans toucher au pipeline de sécurité (app/pipeline.py) ni aux
couches de validation (app/prompt_guard.py, app/sql_validator.py) : ces
dernières traitent toujours la sortie du LLM comme non fiable, quel que soit
le backend utilisé (principe zero-trust, chapitre 4 du projet).

Backends disponibles :
- AnthropicBackend         : API Anthropic (payant après crédit d'essai)
- OllamaBackend             : modèles open source en local (100% gratuit,
                              nécessite Ollama installé — https://ollama.com)
- OpenAICompatibleBackend   : toute API exposant le format de complétion de
                              chat compatible OpenAI (Groq, Gemini, Together AI,
                              Fireworks, DeepSeek, LM Studio, vLLM local...).
                              Google expose officiellement un point d'accès
                              compatible OpenAI pour Gemini, donc gemini-2.5-flash
                              est utilisable sans code spécifique (preset "gemini").
                              Plusieurs de ces fournisseurs offrent un niveau
                              gratuit ou nettement moins cher qu'Anthropic.

Chaque backend expose la même méthode 'generate(system, messages, max_tokens,
temperature) -> str', ce qui permet à app/agent.py de rester inchangé quel
que soit le choix effectué.
"""
from __future__ import annotations
import os
import json
from abc import ABC, abstractmethod

from dotenv import load_dotenv

load_dotenv()

import requests


class LLMBackend(ABC):
    name: str = "backend"

    @abstractmethod
    def generate(self, system: str, messages: list[dict], max_tokens: int = 300,
                 temperature: float = 0.0) -> str:
        """Retourne le texte généré (une seule chaîne). 'messages' est une
        liste de dicts {"role": "user"|"assistant", "content": str}."""
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Anthropic (API officielle Claude — payant après crédit d'essai)
# ---------------------------------------------------------------------------
class AnthropicBackend(LLMBackend):
    name = "anthropic"

    def __init__(self, api_key: str | None = None, model: str = "claude-sonnet-4-6"):
        from anthropic import Anthropic
        resolved_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not resolved_key:
            raise ValueError("ANTHROPIC_API_KEY manquant (voir README.md, section Configuration).")
        self.client = Anthropic(api_key=resolved_key)
        self.model = model

    def generate(self, system, messages, max_tokens=300, temperature=0.0):
        response = self.client.messages.create(
            model=self.model, max_tokens=max_tokens, temperature=temperature,
            system=system, messages=messages,
        )
        return "".join(b.text for b in response.content if b.type == "text")


# ---------------------------------------------------------------------------
# Ollama — modèles open source exécutés en local, 100% gratuit, aucune clé API
# Nécessite Ollama installé (https://ollama.com) et un modèle téléchargé, ex :
#     ollama pull llama3.1
#     ollama pull qwen2.5-coder      (spécialisé code/SQL, recommandé ici)
#     ollama pull mistral
# ---------------------------------------------------------------------------
class OllamaBackend(LLMBackend):
    name = "ollama"

    def __init__(self, model: str = "qwen2.5-coder", base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url.rstrip("/")

    def generate(self, system, messages, max_tokens=300, temperature=0.0):
        chat_messages = [{"role": "system", "content": system}] + messages
        resp = requests.post(
            f"{self.base_url}/api/chat",
            json={
                "model": self.model,
                "messages": chat_messages,
                "stream": False,
                "options": {"temperature": temperature, "num_predict": max_tokens},
            },
            timeout=120,
        )
        if resp.status_code != 200:
            raise RuntimeError(
                f"Erreur Ollama ({resp.status_code}) : {resp.text}\n"
                f"Vérifiez qu'Ollama tourne ('ollama serve') et que le modèle "
                f"'{self.model}' est téléchargé ('ollama pull {self.model}')."
            )
        data = resp.json()
        return data.get("message", {}).get("content", "")


# ---------------------------------------------------------------------------
# API compatibles OpenAI (Groq, Together AI, Fireworks, DeepSeek, LM Studio,
# vLLM local...) — plusieurs offrent un niveau gratuit ou low-cost.
# Exemples de base_url :
#   Groq        : https://api.groq.com/openai/v1   (modèles Llama/Mixtral, gratuit avec limites)
#   Together AI : https://api.together.xyz/v1
#   DeepSeek    : https://api.deepseek.com/v1
#   LM Studio (local) : http://localhost:1234/v1
# ---------------------------------------------------------------------------
class OpenAICompatibleBackend(LLMBackend):
    name = "openai_compatible"

    def __init__(self, base_url: str, api_key: str | None = None, model: str = "llama-3.3-70b-versatile"):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or os.environ.get("LLM_API_KEY", "")
        self.model = model

    def generate(self, system, messages, max_tokens=300, temperature=0.0):
        chat_messages = [{"role": "system", "content": system}] + messages
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        resp = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json={
                "model": self.model,
                "messages": chat_messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            },
            timeout=60,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Erreur API ({resp.status_code}) : {resp.text}")
        data = resp.json()
        return data["choices"][0]["message"]["content"]


# ---------------------------------------------------------------------------
# Fabrique — construit le backend à partir d'une simple chaîne de configuration
# ---------------------------------------------------------------------------
def build_backend(provider: str, **kwargs) -> LLMBackend:
    """
    provider : "anthropic" | "ollama" | "groq" | "openai_compatible"
    kwargs   : paramètres spécifiques (api_key, model, base_url...)
    """
    provider = provider.lower()
    if provider == "anthropic":
        return AnthropicBackend(**kwargs)
    if provider == "ollama":
        return OllamaBackend(**kwargs)
    if provider == "groq":
        kwargs.setdefault("base_url", "https://api.groq.com/openai/v1")
        kwargs.setdefault("model", "llama-3.3-70b-versatile")
        kwargs.setdefault("api_key", os.environ.get("GROQ_API_KEY"))
        return OpenAICompatibleBackend(**kwargs)
    if provider == "gemini":
        # Google expose un point d'accès officiellement compatible OpenAI pour
        # Gemini (https://ai.google.dev/gemini-api/docs/openai). Cela permet de
        # réutiliser OpenAICompatibleBackend sans code spécifique.
        kwargs.setdefault("base_url", "https://generativelanguage.googleapis.com/v1beta/openai")
        kwargs.setdefault("model", "gemini-2.5-flash")
        kwargs.setdefault("api_key", os.environ.get("GEMINI_API_KEY"))
        return OpenAICompatibleBackend(**kwargs)
    if provider == "openai_compatible":
        return OpenAICompatibleBackend(**kwargs)
    raise ValueError(f"Backend inconnu : {provider}")
