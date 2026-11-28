# 0001 · Medallion com dbt e dois targets (DuckDB e BigQuery)

- **Status:** aceita
- **Data:** 2026-11-28

## Contexto

O Data Lake da escola fica no Google Cloud (BigQuery), mas o desenvolvimento e o CI precisam rodar sem custo e sem credencial. As fontes chegam como arquivos (CSV e o export do GA4 em Parquet).

## Decisão

- Três camadas: **Bronze** (como chegou, com metadados de carga e um snapshot por lote), **Silver** (tipado, limpo, deduplicado, com quarentena) e **Gold** (star schema com as regras de negócio).
- A Bronze é carregada por script (`load_bronze.py`), idempotente por lote. Silver e Gold são modelos dbt.
- O mesmo projeto dbt tem dois targets: `dev` (DuckDB) e `bigquery`. Toda diferença de dialeto fica em macros com `adapter.dispatch` em `macros/cross_db.sql`; os modelos não têm SQL específico de banco.
- Configurações só do BigQuery (partição e cluster) entram por `config()` condicionado a `target.type`.

## Consequências

- O CI roda o pipeline inteiro no DuckDB e compila tudo para o BigQuery, validando a sintaxe no dialeto do BigQuery.
- Restrições do BigQuery que o parser não pega (LEFT JOIN só com igualdade, QUALIFY com WHERE) precisam de cuidado na revisão.
- Uma função nova de dialeto exige as duas implementações na macro.
