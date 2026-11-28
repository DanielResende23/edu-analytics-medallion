"""Confere se o lote chegou completo na landing zone antes de carregar a Bronze.

Falha (exit 1) se faltar arquivo ou se algum estiver vazio. No Airflow, esta é a tarefa
que segura o pipeline quando uma fonte atrasa; com retry, ela tenta de novo em 5 minutos.

Uso: uv run python scripts/check_landing.py --batch-date 2026-10-31
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from load_bronze import CSV_SOURCES, LANDING  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-date", required=True)
    args = parser.parse_args()

    missing = []
    for rel, _ in CSV_SOURCES.values():
        path = LANDING / rel
        if not path.exists() or path.stat().st_size < 50:
            missing.append(rel)
    if not list((LANDING / "ga4" / "events").glob("**/*.parquet")):
        missing.append("ga4/events/*.parquet")

    if missing:
        print(f"Lote {args.batch_date} incompleto. Faltando: {', '.join(missing)}")
        return 1
    print(f"Lote {args.batch_date}: {len(CSV_SOURCES) + 1} fontes presentes na landing zone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
