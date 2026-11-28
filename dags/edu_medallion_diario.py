"""DAG diário: landing -> Bronze -> Silver -> Gold -> Power BI.

- Agenda de segunda a sexta às 07:00 (America/Sao_Paulo): o modelo do Power BI atualiza às 09:00
  com folga para atraso das fontes.
- O lote é o `ds` do Airflow, então reprocessar um dia é um backfill:
  airflow dags backfill edu_medallion_diario -s 2026-10-01 -e 2026-10-31
  (a carga da Bronze é idempotente e a Silver lê sempre o último lote).
- O target (DuckDB local ou BigQuery) vem da Variable `edu_dbt_target`.
- As tarefas são montadas a partir de pipeline/steps.py, a mesma lista que o runner local usa.
"""

from __future__ import annotations

import os
import sys
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow import DAG
from airflow.models import Variable
from airflow.utils.task_group import TaskGroup

try:  # Airflow 3
    from airflow.providers.standard.operators.bash import BashOperator
except ImportError:  # Airflow 2
    from airflow.operators.bash import BashOperator

PROJECT_DIR = Path(os.environ.get("EDU_PROJECT_DIR", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(PROJECT_DIR))

from pipeline.steps import STEPS  # noqa: E402

DEFAULT_ARGS = {
    "owner": "analytics-engineering",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "retry_exponential_backoff": True,
    "execution_timeout": timedelta(minutes=45),
}

with DAG(
    dag_id="edu_medallion_diario",
    description="Captação, matrícula, permanência e evasão: Medallion com dbt e Power BI",
    schedule="0 7 * * 1-5",
    start_date=pendulum.datetime(2026, 10, 1, tz="America/Sao_Paulo"),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["educacao", "medallion", "dbt"],
    doc_md=__doc__,
) as dag:
    target = Variable.get("edu_dbt_target", default_var="dev")
    groups: dict[str, TaskGroup] = {}
    tasks = {}
    for step in STEPS:
        if step.group not in groups:
            groups[step.group] = TaskGroup(group_id=step.group)
        tasks[step.task_id] = BashOperator(
            task_id=step.task_id,
            task_group=groups[step.group],
            bash_command=step.command.format(batch_date="{{ ds }}", target=target),
            cwd=str(PROJECT_DIR),
            env={**os.environ, "DBT_TARGET": target},
            doc_md=step.description,
        )
    for step in STEPS:
        for up in step.upstream:
            tasks[up] >> tasks[step.task_id]
