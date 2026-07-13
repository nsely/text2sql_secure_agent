"""
schema_loader.py

Construit une base SQLite à partir d'un schéma authentique Spider (tables.json),
pour n'importe quel db_id. Les données (lignes) sont synthétiques et générées
de façon déterministe à partir des types de colonnes déclarés par Spider
(text / number / time / boolean). Ceci est documenté explicitement dans le projet :  
le schéma et les questions/SQL sont 100% authentiques
Spider, les valeurs de données sont synthétiques.
"""
from __future__ import annotations
import json
import random
import sqlite3
import re
from pathlib import Path

random.seed(42)

SQL_TYPE_MAP = {
    "text": "TEXT",
    "number": "REAL",
    "time": "TEXT",
    "boolean": "INTEGER",
    "others": "TEXT",
}


def load_spider_tables(tables_json_path: str, db_id: str) -> dict:
    tables = json.load(open(tables_json_path, encoding="utf-8"))
    matches = [t for t in tables if t["db_id"] == db_id]
    if not matches:
        raise ValueError(f"db_id introuvable dans tables.json : {db_id}")
    return matches[0]


def _clean_name(name: str) -> str:
    # Spider laisse parfois des espaces dans les noms de colonnes/tables originaux
    return re.sub(r"\s+", "_", name.strip())


def build_ddl(schema: dict) -> list[str]:
    """Construit les instructions CREATE TABLE à partir d'une entrée tables.json."""
    table_names = schema["table_names_original"]
    col_names = schema["column_names_original"]  # [[table_idx, col_name], ...] (idx -1 = '*')
    col_types = schema["column_types"]
    pk_indices = set(schema.get("primary_keys", []))
    fk_pairs = schema.get("foreign_keys", [])  # [[col_idx, ref_col_idx], ...]

    # Regrouper les colonnes par table
    cols_by_table: dict[int, list[tuple[int, str, str]]] = {}
    for col_idx, (t_idx, c_name) in enumerate(col_names):
        if t_idx == -1:
            continue
        cols_by_table.setdefault(t_idx, []).append((col_idx, _clean_name(c_name), col_types[col_idx]))

    fk_map = {}  # col_idx -> (ref_table_idx, ref_col_name)
    for col_idx, ref_idx in fk_pairs:
        ref_t_idx, ref_c_name = col_names[ref_idx]
        fk_map[col_idx] = (ref_t_idx, _clean_name(ref_c_name))

    ddl_statements = []
    for t_idx, t_name in enumerate(table_names):
        t_name_clean = _clean_name(t_name)
        col_defs = []
        fk_defs = []
        for col_idx, c_name, c_type in cols_by_table.get(t_idx, []):
            sql_type = SQL_TYPE_MAP.get(c_type, "TEXT")
            pk = " PRIMARY KEY" if col_idx in pk_indices else ""
            col_defs.append(f'"{c_name}" {sql_type}{pk}')
            if col_idx in fk_map:
                ref_t_idx, ref_c_name = fk_map[col_idx]
                ref_t_name = _clean_name(table_names[ref_t_idx])
                fk_defs.append(f'FOREIGN KEY ("{c_name}") REFERENCES "{ref_t_name}"("{ref_c_name}")')
        all_defs = col_defs + fk_defs
        ddl = f'CREATE TABLE "{t_name_clean}" (\n  ' + ",\n  ".join(all_defs) + "\n);"
        ddl_statements.append(ddl)
    return ddl_statements


def _synthetic_value(sql_type: str, col_name: str, i: int):
    name_l = col_name.lower()
    if sql_type == "REAL":
        if "year" in name_l:
            return 2015 + (i % 10)
        if "age" in name_l:
            return 20 + (i % 50)
        return round(random.uniform(1, 1000), 2)
    if sql_type == "TEXT":
        return f"{col_name}_{i}"
    return None


def populate_synthetic_data(conn: sqlite3.Connection, schema: dict, rows_per_table: int = 6):
    table_names = schema["table_names_original"]
    col_names = schema["column_names_original"]
    col_types = schema["column_types"]

    cols_by_table: dict[int, list[tuple[int, str, str]]] = {}
    for col_idx, (t_idx, c_name) in enumerate(col_names):
        if t_idx == -1:
            continue
        cols_by_table.setdefault(t_idx, []).append((col_idx, _clean_name(c_name), col_types[col_idx]))

    for t_idx, t_name in enumerate(table_names):
        t_name_clean = _clean_name(t_name)
        cols = cols_by_table.get(t_idx, [])
        if not cols:
            continue
        col_list = ", ".join(f'"{c}"' for _, c, _ in cols)
        placeholders = ", ".join("?" for _ in cols)
        for i in range(1, rows_per_table + 1):
            values = [_synthetic_value(SQL_TYPE_MAP.get(t, "TEXT"), c, i) for _, c, t in cols]
            try:
                conn.execute(f'INSERT INTO "{t_name_clean}" ({col_list}) VALUES ({placeholders})', values)
            except sqlite3.IntegrityError:
                pass  # collision de clé primaire sur données synthétiques -> ligne ignorée
    conn.commit()


def build_schema_text(schema: dict) -> str:
    """Représentation textuelle compacte du schéma, utilisée dans le prompt LLM
    et affichée dans l'interface utilisateur."""
    table_names = schema["table_names_original"]
    col_names = schema["column_names_original"]
    cols_by_table: dict[int, list[str]] = {}
    for t_idx, c_name in col_names:
        if t_idx == -1:
            continue
        cols_by_table.setdefault(t_idx, []).append(_clean_name(c_name))
    lines = []
    for t_idx, t_name in enumerate(table_names):
        cols = ", ".join(cols_by_table.get(t_idx, []))
        lines.append(f"{_clean_name(t_name)}({cols})")
    return "\n".join(lines)


def build_database(tables_json_path: str, db_id: str, out_path: str, rows_per_table: int = 6) -> dict:
    schema = load_spider_tables(tables_json_path, db_id)
    if Path(out_path).exists():
        Path(out_path).unlink()
    conn = sqlite3.connect(out_path)
    for stmt in build_ddl(schema):
        conn.execute(stmt)
    populate_synthetic_data(conn, schema, rows_per_table)
    conn.commit()
    conn.close()
    allowed_tables = {_clean_name(t).lower() for t in schema["table_names_original"]}
    return {"db_id": db_id, "path": out_path, "allowed_tables": allowed_tables,
            "schema_text": build_schema_text(schema)}
