"""Testes do pipeline: a lista de etapas é um DAG válido e o DAG do Airflow carrega sem erro."""

from __future__ import annotations

import sys
from graphlib import TopologicalSorter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.steps import STEPS, render  # noqa: E402


def test_task_ids_unicos():
    ids = [s.task_id for s in STEPS]
    assert len(ids) == len(set(ids))


def test_dependencias_existem_e_sem_ciclo():
    ids = {s.task_id for s in STEPS}
    for s in STEPS:
        assert set(s.upstream) <= ids, f"{s.task_id} depende de tarefa inexistente"
    order = list(TopologicalSorter({s.task_id: set(s.upstream) for s in STEPS}).static_order())
    assert order.index("carregar_bronze") < order.index("silver") < order.index("gold") < order.index("exportar_gold_powerbi")


def test_comandos_recebem_lote_e_target():
    for s in STEPS:
        cmd = render(s, "2026-10-31", "bigquery")
        assert "{" not in cmd, f"placeholder sem valor em {s.task_id}"
    assert "--batch-date 2026-10-31" in render(STEPS[1], "2026-10-31", "dev")
    assert all("--target bigquery" in render(s, "x", "bigquery") for s in STEPS if s.command.startswith("dbt"))


def test_dag_airflow_carrega():
    pytest.importorskip("airflow", reason="Airflow não instalado (roda no CI, em Linux)")
    from airflow.models import DagBag

    bag = DagBag(dag_folder=str(ROOT / "dags"), include_examples=False)
    assert not bag.import_errors, bag.import_errors
    dag = bag.get_dag("edu_medallion_diario")
    assert dag is not None
    assert len(dag.tasks) == len(STEPS)
    gold = dag.get_task("transformacao.gold")
    assert "transformacao.silver" in gold.upstream_task_ids
