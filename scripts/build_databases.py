"""
scripts/build_databases.py

Construit les bases SQLite de démonstration à partir des schémas Spider
authentiques (data/spider_annotations/tables.json). Les données (lignes)
sont synthétiques — voir app/schema_loader.py pour la justification complète.

Usage :
    python scripts/build_databases.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.schema_loader import build_database

TABLES_JSON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "spider_annotations", "tables.json")
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "databases")

DATABASES = ["concert_singer", "farm", "voter_1"]

def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for db_id in DATABASES:
        out_path = os.path.join(OUT_DIR, f"{db_id}.sqlite")
        info = build_database(TABLES_JSON, db_id, out_path, rows_per_table=8)
        print(f"[OK] {db_id} -> {out_path}")
        print(f"     tables autorisées : {sorted(info['allowed_tables'])}")

if __name__ == "__main__":
    main()
