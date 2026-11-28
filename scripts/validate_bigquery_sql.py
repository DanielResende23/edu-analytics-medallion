"""Valida a sintaxe do SQL compilado para o BigQuery, sem conta no Google Cloud.

Passos (o CI faz o mesmo):
  1. dbt compile --target bigquery --target-path target_bq  (com credencial fictícia, sem conectar)
  2. uv run --with sqlglot python scripts/validate_bigquery_sql.py

Cada modelo e teste compilado é analisado com o parser do dialeto BigQuery do sqlglot.
"""

from __future__ import annotations

import sys
from pathlib import Path

import sqlglot
from sqlglot.errors import ParseError

ROOT = Path(__file__).resolve().parents[1]
COMPILED = ROOT / "dbt" / "target_bq" / "compiled"


def main() -> int:
    files = sorted(COMPILED.rglob("*.sql"))
    if not files:
        print("Nada compilado em dbt/target_bq. Rode o dbt compile com --target bigquery antes.")
        return 1
    errors = []
    for f in files:
        try:
            sqlglot.parse(f.read_text(encoding="utf-8"), read="bigquery")
        except ParseError as e:
            errors.append((f.relative_to(COMPILED), str(e).splitlines()[0]))
    for path, msg in errors:
        print(f"ERRO {path}: {msg}")
    print(f"{len(files) - len(errors)} de {len(files)} arquivos com SQL válido para o BigQuery.")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
