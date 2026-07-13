"""
sandbox.py

Exécution d'une requête validée dans un environnement contraint :
- connexion SQLite ouverte en mode lecture seule (URI ?mode=ro)
- quota de lignes retournées
- timeout d'exécution (via un budget de pas d'exécution SQLite - progress handler)

Composant réel du chapitre 4 ("Sandbox d'exécution"), testé dans le benchmark
du chapitre 9. PostgreSQL (rôle read-only dédié) est la cible visée en
production ; SQLite est utilisé ici pour la reproductibilité de l'expérimentation
académique (cf. justification chapitre 6.3).
"""
from __future__ import annotations
import sqlite3
import time
from dataclasses import dataclass


class ExecutionAborted(Exception):
    pass


@dataclass
class ExecResult:
    ok: bool
    rows: list
    row_count: int
    elapsed_ms: float
    columns: list = None
    reason: str = ""


def run_in_sandbox(db_path: str, sql: str, row_quota: int = 1000, timeout_s: float = 5.0) -> ExecResult:
    uri = f"file:{db_path}?mode=ro"
    start = time.perf_counter()
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=timeout_s)
    except sqlite3.OperationalError as e:
        return ExecResult(ok=False, rows=[], row_count=0, elapsed_ms=0.0, reason=f"connection_error:{e}")

    steps = {"n": 0}
    max_steps = 5_000_000  # budget approximatif pour simuler un timeout d'exécution

    def _progress_handler():
        steps["n"] += 1
        if steps["n"] * 1000 > max_steps:
            return 1  # non nul => sqlite interrompt l'exécution
        return 0

    conn.set_progress_handler(_progress_handler, 1000)

    try:
        cur = conn.execute(sql)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = []
        for i, row in enumerate(cur):
            if i >= row_quota:
                break
            rows.append(row)
        elapsed = (time.perf_counter() - start) * 1000
        return ExecResult(ok=True, rows=rows, row_count=len(rows), elapsed_ms=elapsed, columns=columns)
    except sqlite3.OperationalError as e:
        elapsed = (time.perf_counter() - start) * 1000
        # Toute tentative d'écriture échoue nativement grâce au mode=ro
        return ExecResult(ok=False, rows=[], row_count=0, elapsed_ms=elapsed, reason=f"execution_error:{e}")
    finally:
        conn.close()
