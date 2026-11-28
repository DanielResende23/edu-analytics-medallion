# Regras do projeto para o Claude Code

Projeto de analytics engineering: landing → Bronze → Silver → Gold (dbt) → Power BI (PBIP/TMDL), orquestrado por Airflow. Dados fictícios.

## Antes de mudar qualquer coisa

1. Leia o README (arquitetura e números) e as decisões em `docs/decisions/`.
2. Ache o item no `docs/backlog.md`; sem item, proponha um antes de construir.

## Regras

- **Camadas:** Bronze não transforma; Silver tipa, padroniza, deduplica e manda reprovado para quarentena; regra de negócio só na Gold. Nada de regra de linha em DAX (ADR 0005).
- **Dialeto:** nenhum SQL específico de banco nos modelos. Função nova de data, texto, hash ou GA4 vira macro em `dbt/macros/cross_db.sql` com implementação `default__` (DuckDB) e `bigquery__`.
- **BigQuery:** LEFT JOIN só com igualdade no ON; QUALIFY sempre com WHERE; tipos `string`, `bigint`, `numeric`, `date`.
- **Testes:** todo modelo novo tem chave testada (unique/not_null ou `unique_combination`) e integridade com as dimensões. Mudança de número exige teste de reconciliação.
- **Pipeline:** etapa nova entra em `pipeline/steps.py` (o DAG e o runner leem de lá), nunca só no DAG.
- **Power BI:** não editar TMDL/PBIR à mão; mude `scripts/build_pbip.py` e gere de novo. Medida nova sempre com descrição, formato e pasta.
- **Validação antes de entregar:** `uv run python scripts/run_pipeline.py`, `uv run pytest -q` e, se mexeu em SQL, compile para o BigQuery e rode `scripts/validate_bigquery_sql.py`.
- **Commits:** mensagem com a chave do backlog (`EDU-12: ...`).
- **Dados:** só os gerados por `scripts/generate_landing_data.py`. Nunca dados reais de clientes.
