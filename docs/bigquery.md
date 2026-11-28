# Rodando no BigQuery

O projeto roda no DuckDB por padrão. Para o BigQuery (o sandbox gratuito basta):

```bash
uv sync --group bigquery
gcloud auth application-default login
export GCP_PROJECT=<seu-projeto>          # no PowerShell: $env:GCP_PROJECT = "<seu-projeto>"
export GCP_LOCATION=US

uv run python scripts/generate_landing_data.py
uv run python scripts/run_pipeline.py --batch-date 2026-10-31 --target bigquery
```

O que acontece:

| Etapa | No BigQuery |
|---|---|
| Bronze | `load_bronze.py --target bigquery` carrega cada arquivo numa tabela temporária e insere no dataset `bronze` com os metadados, substituindo só o lote do dia. Em produção, a landing seria um bucket do Cloud Storage. |
| Silver e Gold | `dbt build --target bigquery` cria os datasets `silver` e `gold`. |
| GA4 | `event_params` é `ARRAY<STRUCT>`; a macro `ga4_param` lê cada chave com `(SELECT ... FROM UNNEST(event_params) WHERE key = ...)`. |
| Custo | `slv_ga4_events` e `fct_ga4_sessoes_dia` são particionadas por data e clusterizadas; consultas filtradas por período leem só as partições do período. |
| Power BI | o modelo semântico troca `Parquet.Document` por `GoogleBigQuery.Database` (ver `powerbi/README.md`). |

## Diferenças de dialeto tratadas nas macros

| Macro | DuckDB | BigQuery |
|---|---|---|
| `parse_date_br` | `try_strptime(x, '%d/%m/%Y')` | `SAFE.PARSE_DATE('%d/%m/%Y', x)` |
| `parse_decimal_br` | `try_cast(... as decimal(18,2))` | `SAFE_CAST(... AS NUMERIC)` |
| `parse_iso_ts` | `try_cast(... as timestamp)` | `SAFE_CAST(... AS DATETIME)` |
| `ga4_param` | `list_filter(event_params, ...)` | `UNNEST(event_params)` |
| `micros_to_ts` | `make_timestamp(x)` | `DATETIME(TIMESTAMP_MICROS(x))` |
| `hash_int` | `hash(x)` | `FARM_FINGERPRINT(x)` |
| `date_series`, `int_series` | `range(...)` | `GENERATE_DATE_ARRAY`, `GENERATE_ARRAY` |

## Validação sem conta (CI)

O job `bigquery-sql` do CI cria uma credencial fictícia (só para o dbt compilar, sem conectar), roda `dbt compile --target bigquery` e analisa cada SQL compilado com o parser do dialeto BigQuery do sqlglot. Resultado atual: 79 de 79 arquivos válidos.

Isso garante sintaxe, não execução. Restrições semânticas do BigQuery (LEFT JOIN só com igualdade, QUALIFY com WHERE) estão no CLAUDE.md e foram revisadas à mão.
