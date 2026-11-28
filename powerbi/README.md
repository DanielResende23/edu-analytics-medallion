# Power BI (PBIP)

`EduAnalytics.pbip` abre o relatório e o modelo semântico em formato texto:

- `EduAnalytics.SemanticModel/definition/` — modelo em TMDL: 11 tabelas da Gold + `_Medidas` (31 medidas), 17 relacionamentos, parâmetro `pGoldPath`.
- `EduAnalytics.Report/definition/` — relatório em PBIR: 3 páginas (Visão geral, Permanência e evasão, Captação e mídia).

Os dois são gerados por `scripts/build_pbip.py`. Não edite à mão: mude o script e gere de novo.

## Abrir no Power BI Desktop

1. Rode o pipeline (gera `powerbi/data/*.parquet`): `uv run python scripts/run_pipeline.py`.
2. Clone o repositório em `C:\edu-analytics-medallion` (caminho curto também evita o limite de 260 caracteres do Windows). Em outro lugar, ajuste o parâmetro: **Transformar dados > Gerenciar parâmetros > pGoldPath**, com a barra no fim (`...\powerbi\data\`).
3. Abra `powerbi/EduAnalytics.pbip` e clique em **Atualizar**.

## Ler do BigQuery em vez dos Parquet

Troque a partição de cada tabela por:

```m
let
    Fonte = GoogleBigQuery.Database([BillingProject = "<seu-projeto>"]),
    Projeto = Fonte{[Name = "<seu-projeto>"]}[Data],
    Gold = Projeto{[Name = "gold", Kind = "Schema"]}[Data],
    Tabela = Gold{[Name = "fct_matriculas", Kind = "Table"]}[Data]
in
    Tabela
```

Em Import, o refresh lê a tabela inteira uma vez por atualização. Em DirectQuery, cada visual vira uma consulta cobrada por bytes lidos; por isso as tabelas grandes da Gold são particionadas por data.
