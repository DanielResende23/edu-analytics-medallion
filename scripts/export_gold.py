"""Exporta as tabelas da Gold em Parquet para o modelo semântico do Power BI (modo local).

No target BigQuery não há exportação: o modelo semântico lê o dataset `gold` direto
pelo conector do BigQuery (ver powerbi/README.md).

Uso: uv run python scripts/export_gold.py [--target dev]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = ROOT / "warehouse" / "edu.duckdb"
OUT = ROOT / "powerbi" / "data"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default="dev")
    args = parser.parse_args()
    if args.target == "bigquery":
        print("Target BigQuery: o Power BI lê o dataset gold direto. Nada a exportar.")
        return 0

    OUT.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(WAREHOUSE), read_only=True) as con:
        tables = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'gold' ORDER BY 1"
        ).fetchall()]
        for t in tables:
            path = (OUT / f"{t}.parquet").as_posix()
            # tipos que o Power Query lê sem ajuste: decimal e inteiros grandes viram double/bigint
            cols = con.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = 'gold' AND table_name = ? ORDER BY ordinal_position", [t]
            ).fetchall()
            exprs = []
            for name, dtype in cols:
                if dtype.startswith("DECIMAL") or dtype == "HUGEINT":
                    exprs.append(f'CAST("{name}" AS DOUBLE) AS "{name}"')
                else:
                    exprs.append(f'"{name}"')
            con.execute(f"COPY (SELECT {', '.join(exprs)} FROM gold.{t}) TO '{path}' (FORMAT PARQUET, COMPRESSION ZSTD)")
            n = con.execute(f"SELECT count(*) FROM gold.{t}").fetchone()[0]
            print(f"  powerbi/data/{t}.parquet: {n:,} linhas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
