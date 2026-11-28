# Power BI (PBIP)

`EduAnalytics.pbip` abre o relatório e o modelo semântico em formato texto:

- `EduAnalytics.SemanticModel/definition/` — modelo em TMDL: 11 tabelas da Gold + `_Medidas` (31 medidas), 17 relacionamentos, parâmetro `pGoldPath`.
- `EduAnalytics.Report/definition/` — relatório em PBIR: 3 páginas (Visão geral, Permanência e evasão, Captação e mídia).

A primeira versão dos dois foi gerada por `scripts/build_pbip.py` a partir do schema da Gold. Depois disso o relatório recebeu ajustes no Power BI Desktop, então **o PBIP salvo é a fonte**: o script recusa sobrescrever um projeto existente (só com `--force`, que apaga os ajustes).

## Layout e storytelling

- Cada página é longa (rola na largura, 1920 × 1728) e tem um **fundo desenhado** (`theme/backgrounds/*.png`, gerado por `scripts/make_backgrounds.py`): cabeçalho escuro com abas e introdução, painel de KPIs, perguntas de negócio como títulos de seção, cartões com a pergunta de cada visual e rodapé com navegação.
- Os visuais ficam **transparentes** por cima. A pergunta está no fundo; o título do visual mostra o **achado**, calculado por uma medida da pasta *7. Narrativa* (ex.: "Com os dois sinais, 71% saem em até 6 meses; sem sinal, 8%").
- Fundo e visuais leem as mesmas coordenadas de `scripts/report_layout.py`, então nunca se desencontram. Para mudar o layout, edite esse arquivo e rode `make_backgrounds.py` e `build_pbip.py`.
- A matriz de comparativos compara o período filtrado com o período anterior (mesmo número de dias) e com o mesmo período do ano anterior; o Δ fica verde quando melhora e vermelho quando piora.
- Navegação pelas abas do cabeçalho e pelos botões do rodapé (botões transparentes sobre o desenho).
- **KPIs com comparação:** duas linhas alinhadas no painel escuro, o valor e a variação (pasta *8. KPIs*). Visão geral e captação comparam com o período anterior; permanência compara a safra filtrada com a do ano anterior.
- **Resumo interativo:** caixa de texto com valores dinâmicos (pasta *9. Resumo*) intercalados com o texto fixo.
- **Ações sugeridas:** regras em ordem de prioridade (pasta *10. Ações*); cada página mostra as 3 primeiras que se aplicam ao filtro atual. As regras ficam em `REGRAS` no `build_pbip.py`.
- Para testar localmente sem gravar o seu caminho no repositório: `EDU_GOLD_PATH=<pasta do projeto>\powerbi\data\` antes de `build_pbip.py`. Antes de commitar, gere de novo sem a variável.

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
