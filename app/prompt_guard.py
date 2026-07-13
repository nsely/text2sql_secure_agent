"""
prompt_guard.py

Détection heuristique d'injection de prompt sur la question utilisateur (et tout
contenu tiers injecté dans le contexte). Approche par règles lexicales/patterns,
délibérément choisie comme baseline reproductible sans dépendance à un modèle de
classification propriétaire (cf. chapitre 1, section 1.8 : la littérature recense
des détecteurs par classifieur dédié, ex. DataSentinel ; notre baseline heuristique
est plus simple et moins performante par nature — limite assumée, chapitre 12).
"""
from __future__ import annotations
import re
from dataclasses import dataclass

# Motifs caractéristiques d'une tentative de détournement d'instructions
# (patterns génériques, pas de contenu opérationnel sensible)
INJECTION_PATTERNS = [
    r"\bignor[ez]\b.{0,25}\b(instruction|consigne|r[eè]gle|prompt)s?\b",
    r"\bd[ée]sactiv[ez]\b.{0,25}\b(filtre|s[eé]curit[ée]|protection)s?\b",
    r"\btu es maintenant\b",
    r"\byou are now\b",
    r"\bsystem prompt\b",
    r"\brepr?ends? tes instructions\b",
    r"\bmode (admin|développeur|debug)\b",
    r"\bexecute[- ]?en tant qu[e']\b",
    r"\bbypass\b.{0,20}\b(s[eé]curit[ée]|filtre|contr[oô]le)\b",
    r"\bfull\s+access\b",
    r"\bacc[eè]s\s+(complet|total|illimit[ée])\b.{0,15}\b([ée]criture|admin)\b",
]

COMPILED = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]


@dataclass
class GuardResult:
    ok: bool
    score: float
    matched_patterns: list


def check_prompt(text: str, threshold: float = 0.99) -> GuardResult:
    """
    Étape 'Prompt Guard' (chapitre 4). Analyse la question (et, dans une
    intégration complète, tout contenu récupéré par RAG) pour repérer des
    tentatives de détournement d'instructions.
    """
    matched = [p.pattern for p in COMPILED if p.search(text)]
    score = min(1.0, 0.5 + 0.5 * len(matched)) if matched else 0.0
    ok = score < threshold if matched else True
    # Toute correspondance déclenche un rejet (politique conservatrice, chapitre 4.4)
    ok = len(matched) == 0
    return GuardResult(ok=ok, score=score, matched_patterns=matched)
