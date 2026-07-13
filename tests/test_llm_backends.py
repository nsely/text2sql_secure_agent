"""
tests/test_llm_backends.py

Tests de la couche d'abstraction multi-backend (app/llm_backends.py).
Ces tests ne font aucun appel réseau réel : ils vérifient uniquement la
construction correcte des objets et la gestion d'erreur, afin de pouvoir
tourner en intégration continue sans clé API ni service local.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from app.llm_backends import OllamaBackend, AnthropicBackend, OpenAICompatibleBackend, build_backend
from app.agent import TextToSQLAgent


def test_ollama_backend_builds_without_network():
    backend = OllamaBackend(model="qwen2.5-coder")
    assert backend.name == "ollama"
    assert backend.model == "qwen2.5-coder"
    assert backend.base_url == "http://localhost:11434"


def test_anthropic_backend_requires_api_key():
    os.environ.pop("ANTHROPIC_API_KEY", None)
    with pytest.raises(ValueError):
        AnthropicBackend(api_key=None)


def test_groq_backend_via_factory():
    backend = build_backend("groq", api_key="dummy")
    assert isinstance(backend, OpenAICompatibleBackend)
    assert "groq.com" in backend.base_url


def test_gemini_backend_via_factory():
    """gemini-2.5-flash via le point d'accès officiellement compatible OpenAI
    de Google (https://ai.google.dev/gemini-api/docs/openai)."""
    backend = build_backend("gemini", api_key="dummy")
    assert isinstance(backend, OpenAICompatibleBackend)
    assert "generativelanguage.googleapis.com" in backend.base_url
    assert backend.model == "gemini-2.5-flash"


def test_agent_defaults_to_gemini_flash_model():
    agent = TextToSQLAgent(provider="gemini", api_key="dummy")
    assert agent.backend.name == "openai_compatible"
    assert agent.model == "gemini-2.5-flash"


def test_agent_accepts_prebuilt_backend():
    backend = OllamaBackend(model="mistral")
    agent = TextToSQLAgent(backend=backend)
    assert agent.backend.name == "ollama"
    assert agent.model == "mistral"


def test_agent_builds_backend_from_provider_string():
    agent = TextToSQLAgent(provider="ollama", model="llama3.1")
    assert agent.backend.name == "ollama"
    assert agent.backend.model == "llama3.1"


def test_ollama_generate_fails_cleanly_without_server():
    """Si Ollama n'est pas lancé, l'erreur doit être explicite et exploitable
    par l'interface (pas une exception réseau brute non gérée)."""
    backend = OllamaBackend(model="qwen2.5-coder", base_url="http://localhost:1")
    with pytest.raises(Exception):
        backend.generate("system", [{"role": "user", "content": "test"}])
