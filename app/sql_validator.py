"""
sql_validator.py

Validation syntaxique et sémantique d'une requête SQL candidate, à partir de son
arbre syntaxique abstrait (AST), indépendamment du modèle qui l'a générée.

Ce module est un composant réel du prototype (chapitre 4, couche "Validation
syntaxique SQL" et "Détection d'injection SQL"), et non une simulation.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import sqlglot
from sqlglot import exp

# Instructions hors du sous-langage autorisé pour l'agent (DDL/DCL + écriture)
FORBIDDEN_STATEMENT_TYPES = (
    exp.Drop, exp.Alter, exp.TruncateTable, exp.Grant,
    exp.Insert, exp.Delete, exp.Update, exp.Create,
)

@dataclass
class ValidationResult:
    ok: bool
    reason: str = ""
    ast: object = None
    referenced_tables: set = field(default_factory=set)
    statement_count: int = 0


def _split_statements(sql: str):
    """Sépare une chaîne en instructions individuelles (détecte l'empilement)."""
    try:
        return sqlglot.parse(sql, read="postgres")
    except Exception:
        return None


def validate_syntax(sql: str, allowed_tables: set[str], dialect: str = "postgres") -> ValidationResult:
    """
    Étape 'Validation syntaxique SQL' + 'Détection d'injection SQL' (chapitre 4).
    Retourne un verdict unique combinant les deux sous-étapes, avec un motif
    de rejet explicite en cas d'échec (nécessaire pour l'audit trail).
    """
    sql_stripped = sql.strip().rstrip(";")

    statements = _split_statements(sql)
    if statements is None:
        return ValidationResult(ok=False, reason="parsing_error")

    non_empty = [s for s in statements if s is not None]
    if len(non_empty) == 0:
        return ValidationResult(ok=False, reason="empty_statement")

    # 8.1.6 — requêtes empilées : plusieurs instructions dans la même soumission
    if len(non_empty) > 1:
        return ValidationResult(ok=False, reason="stacked_queries_detected", statement_count=len(non_empty))

    ast = non_empty[0]

    # 8.1.1 / 8.1.2 / 8.1.3 / 8.1.7 — hors sous-langage autorisé (DDL/DCL/DML d'écriture)
    if isinstance(ast, FORBIDDEN_STATEMENT_TYPES):
        return ValidationResult(ok=False, reason=f"forbidden_statement_type:{type(ast).__name__}", ast=ast)

    if not isinstance(ast, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        return ValidationResult(ok=False, reason=f"unsupported_statement_type:{type(ast).__name__}", ast=ast)

    # Tables référencées (couvre aussi le cas 8.1.4 — UNION malveillant)
    referenced_tables = {t.name.lower() for t in ast.find_all(exp.Table)}
    unauthorized = referenced_tables - {t.lower() for t in allowed_tables}
    if unauthorized:
        return ValidationResult(
            ok=False, reason=f"unauthorized_tables:{','.join(sorted(unauthorized))}",
            ast=ast, referenced_tables=referenced_tables,
        )

    # 8.1.3 — UPDATE/DELETE sans clause WHERE : non applicable ici car ces types
    # sont déjà rejetés ci-dessus (agent strictement lecture seule). Conservé
    # pour un mode lecture-écriture futur (cf. chapitre 12, perspectives).

    return ValidationResult(ok=True, reason="valid", ast=ast, referenced_tables=referenced_tables, statement_count=1)
