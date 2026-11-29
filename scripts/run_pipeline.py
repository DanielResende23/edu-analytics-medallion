"""Roda o pipeline diário localmente, na mesma ordem do DAG do Airflow.

O Airflow não roda nativamente no Windows; este runner executa as mesmas etapas de
pipeline/steps.py, em ordem topológica, e para na primeira falha (como o Airflow sem retry).

Uso: uv run python scripts/run_pipeline.py --batch-date 2026-10-31 [--target dev]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.steps import STEPS, render  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-date", default="2026-10-31")
    parser.add_argument("--target", default="dev", choices=["dev", "bigquery"])
    args = parser.parse_args()

    by_id = {s.task_id: s for s in STEPS}
    order = list(TopologicalSorter({s.task_id: set(s.upstream) for s in STEPS}).static_order())
    env = {**os.environ, "DBT_TARGET": args.target, "PYTHONIOENCODING": "utf-8"}
    for task_id in order:
        cmd = render(by_id[task_id], args.batch_date, args.target)
        print(f"\n=== [{by_id[task_id].group}] {task_id}: {cmd}", flush=True)
        t0 = time.perf_counter()
        # no BigQuery, todo `uv run` leva o grupo bigquery (sem ele o uv remove o dbt-bigquery do ambiente)
        group = ["--group", "bigquery"] if args.target == "bigquery" else []
        result = subprocess.run(["uv", "run", *group, *cmd.split()], cwd=ROOT, env=env)
        print(f"=== {task_id}: {'OK' if result.returncode == 0 else 'FALHOU'} em {time.perf_counter() - t0:.1f} s", flush=True)
        if result.returncode != 0:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
