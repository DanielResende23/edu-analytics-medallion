"""Carga da camada Bronze: landing zone -> schema `bronze` do warehouse.

Regras da Bronze:
- o dado entra como chegou (CSV como texto, GA4 com a estrutura aninhada do export);
- cada linha ganha metadados de carga (_batch_date, _source_file, _ingested_at);
- a carga é idempotente por lote: rodar o mesmo --batch-date de novo substitui só aquele lote.

No BigQuery, o equivalente é `bq load` (ou tabela externa) do bucket da landing para o
dataset `bronze`, com os mesmos metadados; ver docs/bigquery.md.

Uso: uv run python scripts/load_bronze.py --batch-date 2026-10-31
"""

from __future__ import annotations

import argparse
import os
from datetime import date
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
LANDING = ROOT / "data" / "landing"
WAREHOUSE = ROOT / "warehouse" / "edu.duckdb"

# tabela bronze -> (arquivo na landing, delimitador)
CSV_SOURCES = {
    "crm_leads": ("crm/leads.csv", ","),
    "crm_opportunities": ("crm/opportunities.csv", ","),
    "erp_candidatos": ("erp/candidatos.csv", ";"),
    "erp_matriculas": ("erp/matriculas.csv", ";"),
    "erp_candidato_cupom": ("erp/candidato_cupom.csv", ";"),
    "erp_cursos": ("erp/cursos.csv", ";"),
    "fin_mensalidades": ("financeiro/mensalidades.csv", ";"),
    "ava_atividade_semanal": ("ava/atividade_semanal.csv", ","),
    "ads_google_campaign_daily": ("ads/google_ads_campaign_daily.csv", ","),
    "metas_comerciais": ("metas/metas_comerciais.csv", ";"),
}


def load(batch_date: date, warehouse: Path = WAREHOUSE) -> dict[str, int]:
    warehouse.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with duckdb.connect(str(warehouse)) as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS bronze")
        con.execute("CREATE SCHEMA IF NOT EXISTS ops")
        con.execute("""
            CREATE TABLE IF NOT EXISTS ops.bronze_load_log (
                batch_date DATE, table_name VARCHAR, source_file VARCHAR, rows_loaded BIGINT, loaded_at TIMESTAMP
            )
        """)
        for table, (rel, delim) in CSV_SOURCES.items():
            path = (LANDING / rel).as_posix()
            select = f"""
                SELECT *, DATE '{batch_date}' AS _batch_date, '{rel}' AS _source_file, now() AS _ingested_at
                FROM read_csv('{path}', delim = '{delim}', header = true, all_varchar = true)
            """
            counts[table] = _upsert_batch(con, table, select, batch_date, rel)

        ga4_glob = (LANDING / "ga4" / "events" / "**" / "*.parquet").as_posix()
        select = f"""
            SELECT * EXCLUDE (_month), DATE '{batch_date}' AS _batch_date, 'ga4/events' AS _source_file, now() AS _ingested_at
            FROM read_parquet('{ga4_glob}', hive_partitioning = true)
        """
        counts["ga4_events"] = _upsert_batch(con, "ga4_events", select, batch_date, "ga4/events")
    return counts


def _upsert_batch(con: duckdb.DuckDBPyConnection, table: str, select: str, batch_date: date, rel: str) -> int:
    exists = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'bronze' AND table_name = ?", [table]
    ).fetchone()[0]
    if not exists:
        con.execute(f"CREATE TABLE bronze.{table} AS {select} LIMIT 0")
    con.execute(f"DELETE FROM bronze.{table} WHERE _batch_date = ?", [batch_date])
    con.execute(f"INSERT INTO bronze.{table} BY NAME {select}")
    n = con.execute(f"SELECT count(*) FROM bronze.{table} WHERE _batch_date = ?", [batch_date]).fetchone()[0]
    con.execute("INSERT INTO ops.bronze_load_log VALUES (?, ?, ?, ?, now())", [batch_date, table, rel, n])
    return n


def load_bigquery(batch_date: date, project: str, location: str = "US") -> dict[str, int]:
    """Mesma carga no BigQuery: arquivo da landing -> tabela temporária -> dataset `bronze`.

    Requer `uv sync --group bigquery` e `gcloud auth application-default login`.
    Em produção a landing seria um bucket do Cloud Storage e o load leria de gs://.
    """
    from google.cloud import bigquery  # import tardio: dependência opcional

    client = bigquery.Client(project=project, location=location)
    client.create_dataset(f"{project}.bronze", exists_ok=True)
    counts: dict[str, int] = {}
    sources = {t: (rel, d, bigquery.SourceFormat.CSV) for t, (rel, d) in CSV_SOURCES.items()}
    sources["ga4_events"] = ("ga4/events", None, bigquery.SourceFormat.PARQUET)
    sandbox = os.environ.get("EDU_BQ_SANDBOX") == "1"
    for table, (rel, delim, fmt) in sources.items():
        tmp = f"{project}.bronze._tmp_{table}"
        cfg = bigquery.LoadJobConfig(source_format=fmt, write_disposition="WRITE_TRUNCATE")
        if fmt == bigquery.SourceFormat.PARQUET:
            # sem isso o BigQuery cria event_params.list.element e o UNNEST do export real não funciona
            opts = bigquery.ParquetOptions()
            opts.enable_list_inference = True
            cfg.parquet_options = opts  # atribuir pronto: o getter devolve uma cópia
        files = sorted((LANDING / rel).glob("**/*.parquet")) if fmt == bigquery.SourceFormat.PARQUET else [LANDING / rel]
        if fmt == bigquery.SourceFormat.CSV:
            cfg.field_delimiter, cfg.skip_leading_rows, cfg.autodetect = delim, 1, False
            with open(LANDING / rel, encoding="utf-8") as f:
                header = f.readline().strip().split(delim)
            cfg.schema = [bigquery.SchemaField(c, "STRING") for c in header]  # tudo como texto, como no DuckDB
        for i, path in enumerate(files):
            if i:
                cfg.write_disposition = "WRITE_APPEND"
            with open(path, "rb") as f:
                client.load_table_from_file(f, tmp, job_config=cfg).result()
        target = f"{project}.bronze.{table}"
        if sandbox:
            # Sandbox do BigQuery não aceita DML (DELETE/INSERT): recria a tabela com o lote (DDL é permitido).
            # Continua idempotente; só não guarda o histórico de lotes.
            client.query(f"""
                CREATE OR REPLACE TABLE `{target}` AS
                SELECT *, DATE '{batch_date}' AS _batch_date, '{rel}' AS _source_file, CURRENT_TIMESTAMP() AS _ingested_at
                FROM `{tmp}`;
                DROP TABLE `{tmp}`;
            """).result()
            counts[table] = list(client.query(f"SELECT COUNT(*) FROM `{target}`").result())[0][0]
            continue
        client.query(f"""
            CREATE TABLE IF NOT EXISTS `{target}` AS
            SELECT *, DATE '{batch_date}' AS _batch_date, '{rel}' AS _source_file, CURRENT_TIMESTAMP() AS _ingested_at
            FROM `{tmp}` LIMIT 0;
            DELETE FROM `{target}` WHERE _batch_date = DATE '{batch_date}';
            INSERT INTO `{target}`
            SELECT *, DATE '{batch_date}', '{rel}', CURRENT_TIMESTAMP() FROM `{tmp}`;
            DROP TABLE `{tmp}`;
        """).result()
        counts[table] = list(client.query(
            f"SELECT COUNT(*) FROM `{target}` WHERE _batch_date = DATE '{batch_date}'"
        ).result())[0][0]
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-date", type=date.fromisoformat, default=date(2026, 10, 31))
    parser.add_argument("--target", default="dev", choices=["dev", "bigquery"])
    args = parser.parse_args()
    if args.target == "bigquery":
        import os

        counts = load_bigquery(args.batch_date, os.environ["GCP_PROJECT"], os.environ.get("GCP_LOCATION", "US"))
    else:
        counts = load(args.batch_date)
    for table, n in counts.items():
        print(f"  bronze.{table}: {n:,} linhas no lote {args.batch_date}")


if __name__ == "__main__":
    main()
