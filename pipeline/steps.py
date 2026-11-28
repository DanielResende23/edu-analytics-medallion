"""Etapas do pipeline diário, definidas uma vez só.

O DAG do Airflow (dags/edu_medallion_diario.py) e o runner local (scripts/run_pipeline.py)
montam as tarefas a partir desta lista, então o que roda no PC é o mesmo que roda no Airflow.

Cada etapa tem um comando com {batch_date} (data do lote, o `ds` do Airflow) e {target}
(dev = DuckDB, bigquery = BigQuery).
"""

from __future__ import annotations

from dataclasses import dataclass, field

DBT = "dbt {cmd} --project-dir dbt --profiles-dir dbt --target {target}"


@dataclass(frozen=True)
class Step:
    task_id: str
    command: str
    description: str
    upstream: tuple[str, ...] = field(default_factory=tuple)
    group: str = ""


STEPS: list[Step] = [
    Step(
        "checar_landing",
        "python scripts/check_landing.py --batch-date {batch_date}",
        "Confere se todos os arquivos do lote chegaram na landing zone.",
        group="ingestao",
    ),
    Step(
        "carregar_bronze",
        "python scripts/load_bronze.py --batch-date {batch_date} --target {target}",
        "Carrega o lote na Bronze (idempotente: substitui só o lote do dia).",
        upstream=("checar_landing",),
        group="ingestao",
    ),
    Step(
        "freshness_bronze",
        DBT.format(cmd="source freshness", target="{target}"),
        "Falha se a Bronze estiver desatualizada (mais de 50 h).",
        upstream=("carregar_bronze",),
        group="qualidade",
    ),
    Step(
        "silver",
        # buildable: teste entre camadas (ex.: Silver x Gold) só roda quando as duas já existem
        DBT.format(cmd="build --select tag:silver --indirect-selection buildable", target="{target}"),
        "Tipagem, padronização, deduplicação, quarentena e testes da Silver.",
        upstream=("freshness_bronze",),
        group="transformacao",
    ),
    Step(
        "gold",
        DBT.format(cmd="build --select tag:gold --indirect-selection buildable", target="{target}"),
        "Star schema da Gold com regras de negócio e testes de reconciliação.",
        upstream=("silver",),
        group="transformacao",
    ),
    Step(
        "exportar_gold_powerbi",
        "python scripts/export_gold.py --target {target}",
        "Exporta a Gold em Parquet para o modelo semântico local (no BigQuery o Power BI lê direto).",
        upstream=("gold",),
        group="publicacao",
    ),
    Step(
        "docs_dbt",
        DBT.format(cmd="docs generate --static", target="{target}"),
        "Gera a documentação e a linhagem do dbt.",
        upstream=("gold",),
        group="publicacao",
    ),
]


def render(step: Step, batch_date: str, target: str) -> str:
    return step.command.format(batch_date=batch_date, target=target)
