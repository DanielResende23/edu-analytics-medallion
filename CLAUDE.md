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
- **Power BI: o PBIP salvo no Desktop é a fonte.** Ele recebeu ajustes manuais depois da geração. Nunca rode `build_pbip.py --force` sobre ele. Mudança no relatório ou no modelo = edição pontual (Power BI Modeling MCP com o Desktop aberto, ou script de patch que lê o JSON/TMDL atual e altera só o necessário, com o Desktop fechado). Nunca as duas coisas ao mesmo tempo.
- **Caminho dos dados:** o parâmetro `pGoldPath` no Git é `C:\edu-analytics-medallion\powerbi\data\`. Nunca commitar um caminho pessoal (pasta de usuário).
- Medida nova sempre com descrição, formato e pasta. Título de visual = achado (medida em *7. Narrativa*), não o assunto.
- **Fundos:** `scripts/report_layout.py` + `make_backgrounds.py` geram os PNG; se mudar o layout, atualize também a posição dos visuais no PBIP salvo, sem regerar o relatório.
- **Validação antes de entregar:** `uv run python scripts/run_pipeline.py`, `uv run pytest -q` e, se mexeu em SQL, compile para o BigQuery e rode `scripts/validate_bigquery_sql.py`.
- **Commits:** mensagem com a chave do backlog (`EDU-12: ...`).
- **Dados:** só os gerados por `scripts/generate_landing_data.py`. Nunca dados reais de clientes.
