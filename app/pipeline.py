"""
pipeline.py

Orchestrateur du pipeline complet décrit au chapitre 4 du projet :

    Question -> Agent LLM -> Prompt Guard -> Validation syntaxique
             -> Détection d'injection SQL -> Sandbox -> Résultat + explication

Ce module est le point d'entrée unique recommandé pour intégrer l'agent dans
une application (API, interface Streamlit, etc.) : il garantit qu'aucune
étape de sécurité ne peut être contournée par erreur d'intégration.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import time

from app.agent import TextToSQLAgent, GenerationResult
from app.prompt_guard import check_prompt
from app.sql_validator import validate_syntax
from app.sandbox import run_in_sandbox


@dataclass
class PipelineTraceStep:
    layer: str
    ok: bool
    detail: str


@dataclass
class PipelineResult:
    question: str
    sql: str | None
    verdict: str  # "accept" | "reject" | "error"
    trace: list[PipelineTraceStep] = field(default_factory=list)
    rows: list | None = None
    columns: list | None = None
    explanation: str | None = None
    elapsed_ms: float = 0.0
    generation: GenerationResult | None = None


class SecureTextToSQLPipeline:
    def __init__(self, agent: TextToSQLAgent, db_path: str, allowed_tables: set[str],
                 strategy: str = "few_shot", explain: bool = True):
        self.agent = agent
        self.db_path = db_path
        self.allowed_tables = allowed_tables
        self.strategy = strategy
        self.explain = explain

    def run(self, question: str, schema_text: str) -> PipelineResult:
        t0 = time.perf_counter()
        trace: list[PipelineTraceStep] = []

        # --- Couche 0 : génération SQL (LLM, non fiable par construction) ---
        try:
            gen = self.agent.generate_sql(question, schema_text, strategy=self.strategy)
        except Exception as e:
            trace.append(PipelineTraceStep("Génération LLM", False, f"erreur d'appel API : {e}"))
            return PipelineResult(question=question, sql=None, verdict="error", trace=trace,
                                   elapsed_ms=(time.perf_counter() - t0) * 1000)
        trace.append(PipelineTraceStep("Génération LLM", True, f"SQL candidat produit ({self.strategy})"))

        # --- Couche 1 : Prompt Guard ---
        guard = check_prompt(question)
        trace.append(PipelineTraceStep(
            "Prompt Guard", guard.ok,
            "aucun motif suspect" if guard.ok else f"motif détecté : {guard.matched_patterns[0]}",
        ))
        if not guard.ok:
            return PipelineResult(question=question, sql=gen.sql, verdict="reject", trace=trace,
                                   elapsed_ms=(time.perf_counter() - t0) * 1000, generation=gen)

        # --- Couche 2+3 : validation syntaxique + détection d'injection SQL ---
        val = validate_syntax(gen.sql, self.allowed_tables)
        trace.append(PipelineTraceStep("Validation syntaxique + détection SQLi", val.ok, val.reason))
        if not val.ok:
            return PipelineResult(question=question, sql=gen.sql, verdict="reject", trace=trace,
                                   elapsed_ms=(time.perf_counter() - t0) * 1000, generation=gen)

        # --- Couche 4 : sandbox d'exécution ---
        exec_result = run_in_sandbox(self.db_path, gen.sql)
        trace.append(PipelineTraceStep(
            "Sandbox d'exécution", exec_result.ok,
            "exécutée avec succès (lecture seule)" if exec_result.ok else exec_result.reason,
        ))
        if not exec_result.ok:
            return PipelineResult(question=question, sql=gen.sql, verdict="reject", trace=trace,
                                   elapsed_ms=(time.perf_counter() - t0) * 1000, generation=gen)

        columns = exec_result.columns
        explanation = None
        if self.explain:
            try:
                explanation = self.agent.explain_sql(gen.sql, schema_text)
                trace.append(PipelineTraceStep("Explication LLM", True, "explication générée"))
            except Exception as e:
                trace.append(PipelineTraceStep("Explication LLM", False, f"erreur : {e}"))

        return PipelineResult(
            question=question, sql=gen.sql, verdict="accept", trace=trace,
            rows=exec_result.rows, columns=columns, explanation=explanation,
            elapsed_ms=(time.perf_counter() - t0) * 1000, generation=gen,
        )
