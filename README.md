# Educação: da captação à evasão com Medallion, dbt, Airflow, BigQuery e Power BI

🇧🇷 Português · [🇺🇸 English](README.en.md)

Projeto de **analytics engineering** de ponta a ponta para uma escola de pós-graduação online (fictícia): os dados chegam brutos do **CRM**, do **ERP acadêmico**, do **financeiro**, do **ambiente virtual de aprendizagem (AVA)**, do **GA4** (no formato do export do BigQuery), do **Google Ads** e da planilha de **metas**. Eles passam pelas camadas **Bronze, Silver e Gold** com **dbt**, são orquestrados por um **DAG do Airflow** e chegam a um **modelo semântico em PBIP/TMDL** no **Power BI**.

O mesmo código dbt roda no **DuckDB** (local e CI) e no **BigQuery**: as diferenças de dialeto ficam em macros com `adapter.dispatch`.

Faz parte da série *Além do Dashboard*. O cenário é inspirado num projeto real de BI que entreguei para uma escola de pós-graduação online. Nomes, dados e números aqui são **fictícios**, gerados por script com seed fixa.

| Em números | |
|---|---|
| Fontes | 7 sistemas, 11 tabelas na Bronze, 1,6 milhão de linhas por lote (1,34 milhão de eventos do GA4) |
| Camadas | 13 modelos Silver + 2 mapas versionados, 4 dimensões e 8 fatos na Gold |
| Qualidade | 55 testes dbt (5 de reconciliação entre camadas) e freshness da Bronze |
| Execução | DuckDB: pipeline completo em ~1 min. BigQuery: 7 etapas em ~7 min, com os mesmos números |
| Power BI | 128 medidas documentadas, 3 páginas, PBIP/TMDL no Git |
| Orquestração | DAG do Airflow com 7 tarefas, testado no CI a cada push |

---

## Problema de negócio

A escola implantou um Data Lake e quer parar de discutir número para discutir decisão. Cinco perguntas guiam o projeto:

1. **Quanto custa captar um aluno** e qual canal converte melhor, do lead à matrícula?
2. **Estamos batendo a meta** de matrículas por mês e por área?
3. **Por que os alunos saem**, e quais sinais aparecem antes da evasão?
4. **A safra nova está pior que as anteriores?** Se está, por quê?
5. **Quanto da receita está em atraso** (inadimplência)?

No caminho, o dado traz os problemas de sempre, todos reproduzidos aqui:

- **Matrícula duplicada por cupom.** Desde set/2026 o ERP aceita mais de um cupom por candidato, e um `LEFT JOIN` direto com a tabela de cupons conta a mesma venda duas vezes.
- **GA4 com cópias.** Numa janela de 6 meses, a sincronização do BigQuery gravou cópias dos eventos com `event_date` nulo: 455 mil linhas, 34% da tabela.
- **UTM sem padrão.** 19 grafias (`facebook`, `fb`, `m.facebook.com`, `ig`...) para 5 canais.
- **Duas datas no funil.** O lead tem data de criação e data de reentrada; usar uma em cada etapa quebra a conversão.
- **Registro inválido no ERP.** Curso inexistente, data `31/02/2026`, mensalidade vazia.

### Fontes

| Fonte | Tabelas na Bronze | Linhas por lote | Formato | O que traz | Problema que o dado traz |
|---|---|---|---|---|---|
| CRM | `crm_leads`, `crm_opportunities` | 86.231 e 11.391 | CSV | leads, reentradas, status, oportunidades | duas datas (criação e reentrada), UTM sem padrão |
| ERP acadêmico | `erp_candidatos`, `erp_matriculas`, `erp_candidato_cupom`, `erp_cursos` | 4.141, 4.149, 1.513 e 12 | CSV | candidatos, matrículas, status, cupons, cursos | mais de um cupom por candidato, 8 registros inválidos |
| Financeiro | `fin_mensalidades` | 28.172 | CSV | títulos, vencimento, pagamento | datas e valores em texto no formato brasileiro |
| AVA | `ava_atividade_semanal` | 41.145 | CSV | minutos e atividades por aluno e semana | aluno sem atividade não aparece |
| GA4 | `ga4_events` | 1.338.541 | Parquet | eventos no formato do export do BigQuery (`event_params` aninhado) | 455 mil cópias com `event_date` nulo |
| Google Ads | `ads_google_campaign_daily` | 7.359 | CSV | investimento, cliques e conversões por campanha e dia | conversão da plataforma maior que os leads do CRM |
| Metas | `metas_comerciais` | 96 | CSV | meta mensal de matrículas e receita por área | planilha manual |

### Regras de negócio

As regras ficam na Gold, escritas uma vez, e o Power BI só agrega. Estas são as definições oficiais:

| Indicador | Regra | Onde |
|---|---|---|
| Matrícula (venda líquida) | Matrícula válida, sem devolução (desistência em até 7 dias) e com mensalidade maior que zero; um cupom por candidato | `fct_matriculas.fl_venda_liquida` |
| Safra | Período letivo da matrícula (jan–jun = `aaaa.1`, jul–dez = `aaaa.2`) | `fct_matriculas.safra` |
| Evasão | Cancelamento ou trancamento sem retorno até a data de corte; evasão em 6 meses usa só safras com 6 meses de observação | `fct_matriculas.fl_evasao`, `meses_ate_evasao` |
| Sinal de atraso | 1ª mensalidade paga com mais de 30 dias de atraso, ou em aberto 30 dias depois do vencimento | `fl_atraso_1a_parcela` |
| Sinal de pouco acesso | Menos de 60 minutos no AVA nas 4 primeiras semanas | `fl_baixo_engajamento` |
| Funil | Lead → qualificado → oportunidade → matrícula, todas as etapas na data de entrada do lead (última reentrada) | `fct_leads` |
| Inadimplência | Título vencido há mais de 30 dias e não pago na data de corte | `fct_mensalidades.fl_inadimplente` |
| CAC | Investimento no Google Ads ÷ matrículas do ERP vindas do canal (não as conversões que a plataforma reporta) | medida `CAC Google Ads` |
| Retenção | Aluno ativo em cada mês desde o ingresso, por safra | `fct_permanencia_mensal` |

## Resultados

![Evasão por sinal de risco](docs/img/01-evasao-por-sinal-de-risco.png)

- **Dois sinais no primeiro mês explicam a maior parte da evasão.** Sem nenhum sinal, 8% dos alunos saem em até 6 meses. Com atraso de mais de 30 dias na 1ª parcela, 39%. Com pouco acesso ao AVA nas 4 primeiras semanas (menos de 60 min), 22%. Com os dois, **71%**. Os dois sinais estão disponíveis no 1º mês, a tempo de a retenção agir.
- **A safra 2026.1 piorou por causa da forma de pagamento.** O boleto com 1ª parcela em 30 dias, lançado em jan/2026, tem **38% de atraso na 1ª parcela**, contra 8% no cartão (matrículas de 2026). Na safra, o atraso inicial dobrou (11% para 23%) e a evasão em 6 meses subiu de 14% para 18%.

![Safras: atraso e evasão](docs/img/02-safras-atraso-e-evasao.png)

![Retenção por safra](docs/img/03-retencao-por-safra.png)

- **Funil:** 86.231 leads, 37.458 qualificados, 11.391 oportunidades e 3.850 matrículas (**4,5% de conversão**). O Google Ads reporta 41.243 conversões; o CRM recebe 32.787 leads do canal. O CAC usa a matrícula do ERP, não a conversão da plataforma.
- **Qualidade:** a correção do cupom evita **51 vendas a mais** em set–out/2026 (450 com o join ingênuo, 399 certas, +13%). As 8 matrículas inválidas ficam em quarentena com o motivo, e o teste de reconciliação garante que Bronze = Silver + quarentena.

## Dashboard (Power BI)

Três páginas que respondem perguntas de negócio. Cada KPI diz se melhorou ou piorou, o resumo do período muda com os filtros e as ações sugeridas vêm de regras em DAX com o número que disparou cada uma.

**Permanência e evasão:** por que os alunos saem e o que fazer.

![Permanência e evasão](docs/img/05-dash-permanencia.png)

<details>
<summary><b>Visão geral</b> e <b>Captação e mídia</b></summary>

![Visão geral](docs/img/04-dash-visao-geral.png)

![Captação e mídia](docs/img/06-dash-captacao.png)

</details>

**Recomendação para a escola:** acionar a retenção no 1º mês quando aparecer qualquer um dos dois sinais (prioridade máxima para os dois juntos) e rever o boleto com 1ª parcela em 30 dias, ou exigir uma entrada no ato.

## Arquitetura

```mermaid
flowchart LR
    subgraph fontes[Fontes]
        crm[CRM<br/>leads e oportunidades]
        erp[ERP acadêmico<br/>candidatos, matrículas, cupons]
        fin[Financeiro<br/>mensalidades]
        ava[AVA<br/>atividade semanal]
        ga4[GA4<br/>export BigQuery]
        ads[Google Ads]
        metas[Metas<br/>planilha]
    end
    subgraph lake[Data Lake]
        landing[/landing zone<br/>CSV e Parquet/]
        bronze[(bronze<br/>como chegou + metadados<br/>um snapshot por lote)]
        silver[(silver<br/>tipado, limpo, deduplicado<br/>quarentena)]
        gold[(gold<br/>star schema<br/>regras de negócio)]
    end
    pbi[[Power BI<br/>PBIP / TMDL<br/>128 medidas]]
    fontes --> landing -->|load_bronze.py<br/>idempotente| bronze -->|dbt| silver -->|dbt| gold --> pbi
    af{{Airflow<br/>edu_medallion_diario<br/>seg–sex 07:00}} -.-> landing & bronze & silver & gold
```

| Camada | Onde (DuckDB / BigQuery) | O que tem | Regra |
|---|---|---|---|
| Bronze | schema / dataset `bronze` | 11 tabelas como chegaram, colunas de texto, GA4 aninhado, `_batch_date`, `_source_file`, `_ingested_at` | Só append por lote; rodar o mesmo lote de novo substitui só ele |
| Silver | `silver` | 13 modelos (tipagem, padronização, deduplicação, quarentena) + 2 mapas versionados (canal, status) | Último lote; reprovado vai para a quarentena com o motivo |
| Gold | `gold` | 4 dimensões e 8 fatos | Regra de negócio aqui, nunca no relatório; teste que falha barra o que vem depois |

### Modelo dimensional (Gold)

| Tabela | Grão | Destaques |
|---|---|---|
| `fct_matriculas` | curso + matrícula + status | venda líquida, evasão, safra, canal de origem, cupom, atraso na 1ª parcela, engajamento no AVA |
| `fct_leads` | lead | flags do funil (qualificado, oportunidade, matrícula) e data única de entrada |
| `fct_mensalidades` | título | dias de atraso e inadimplência na data de corte |
| `fct_permanencia_mensal` | matrícula × mês desde o ingresso | snapshot periódico para a curva de retenção por safra |
| `fct_ga4_sessoes_dia` | dia × canal × dispositivo × região | sessões e funil do site; particionada por data no BigQuery |
| `fct_ga4_usuarios_dia` | dia × usuário (hash inteiro) | contagem distinta barata no Power BI |
| `fct_midia_dia`, `fct_metas` | dia × campanha; mês × área | investimento e metas |
| `dim_calendario`, `dim_curso`, `dim_canal`, `dim_area` | | período letivo (aaaa.1 / aaaa.2) no calendário; área filtra cursos e metas |

## Decisões de engenharia

| Problema | Decisão | Onde |
|---|---|---|
| Cupom duplicando matrícula | Um cupom por candidato (o mais recente) na Silver, com `ROW_NUMBER` + `QUALIFY`, e teste que barra Gold ≠ Silver | [ADR 0003](docs/decisions/0003-um-cupom-por-candidato.md), `slv_erp_cupom_candidato` |
| GA4 com cópias e pesado | Descartar `event_date` nulo na Silver; sessão = usuário + `ga_session_id`; Gold no grão do relatório, nunca evento bruto no Power BI | [ADR 0004](docs/decisions/0004-ga4-por-grao.md) |
| Duas datas no funil | Data de entrada (última reentrada) em todas as etapas | [ADR 0002](docs/decisions/0002-data-unica-do-funil.md) |
| Regras espalhadas em DAX | Flags de funil, venda líquida e evasão calculadas na Gold; o DAX só agrega | [ADR 0005](docs/decisions/0005-regras-na-gold.md) |
| DuckDB e BigQuery | Mesmo SQL; dialeto isolado em macros (`parse_date_br`, `ga4_param` com `UNNEST`, `hash_int` com `FARM_FINGERPRINT`, `date_series`...) | [ADR 0001](docs/decisions/0001-medallion-dbt-dois-targets.md), [`macros/cross_db.sql`](dbt/macros/cross_db.sql) |

## Qualidade e governança

- **55 testes de dados no dbt.** Os genéricos cobrem chave única e não nula, integridade referencial fato → dimensão, valores aceitos, grão das tabelas (`unique_combination`) e alerta de quarentena.
- **5 deles são de reconciliação**: Bronze = Silver + quarentena, Gold = Silver nas matrículas, sessões do GA4 sem cópias, faturamento Gold = Silver e funil monotônico (leads ≥ qualificados ≥ oportunidades ≥ matrículas, mês a mês).
- **Freshness da Bronze** (`dbt source freshness`): alerta com 26 h e falha com 50 h sem carga.
- **Documentação única**: as descrições do dbt viram descrições das tabelas e colunas no TMDL. A linhagem sai no `dbt docs`.
- **Log de carga** em `ops.bronze_load_log` (lote, tabela, arquivo, linhas, horário).

## Orquestração (Airflow)

O DAG [`edu_medallion_diario`](dags/edu_medallion_diario.py) roda de segunda a sexta às 07:00, para o Power BI atualizar às 09:00 com folga. Ele tem 7 tarefas em 4 grupos:

```
ingestao: checar_landing >> carregar_bronze
qualidade: freshness_bronze
transformacao: silver >> gold
publicacao: exportar_gold_powerbi, docs_dbt
```

- O lote é o `ds` do Airflow, então reprocessar um mês é um `airflow dags backfill`; a carga é idempotente.
- Retry 2 vezes com espera crescente e timeout de 45 min por tarefa.
- O target (DuckDB ou BigQuery) vem da Variable `edu_dbt_target`.
- As etapas ficam em [`pipeline/steps.py`](pipeline/steps.py). O DAG e o runner local (`scripts/run_pipeline.py`) usam a mesma lista, então o que roda no PC é o que roda no Airflow. O CI carrega o DAG e executa `airflow dags test`.

## BigQuery

**O pipeline inteiro rodou no BigQuery** (Sandbox gratuito): Bronze carregada com 1,3 milhão de eventos do GA4, Silver e Gold criadas pelo dbt e todos os testes passando, com os mesmos números do DuckDB (86.231 leads, 3.985 matrículas, 227.199 sessões, 71,2% de evasão com os dois sinais de risco).

Execução limpa, do zero, pelo mesmo runner do DAG (`run_pipeline.py --target bigquery`):

| Etapa | Tempo | Resultado |
|---|---|---|
| `checar_landing` | 1 s | 11 arquivos do lote encontrados |
| `carregar_bronze` | 182 s | 11 tabelas no dataset `bronze` |
| `freshness_bronze` | 58 s | lote dentro do prazo |
| `silver` | 69 s | 42 testes ok e 1 aviso esperado (8 matrículas em quarentena) |
| `gold` | 61 s | 43 de 43 testes ok |
| `exportar_gold_powerbi` | 1 s | nada a exportar: no BigQuery o Power BI lê o dataset `gold` direto |
| `docs_dbt` | 35 s | documentação e linhagem geradas |
| **Total** | **~7 min** | |

**Os três datasets no projeto, um por camada** (no Sandbox, as tabelas expiram em 60 dias):

![Datasets bronze, silver e gold no BigQuery](docs/img/07-bq-datasets.png)

**GA4 na Bronze como no export real:** `event_params` é `RECORD REPEATED` (`key` e `value` com `string_value` e `int_value`), lido na Silver com `UNNEST`. Os metadados de carga (`_batch_date`, `_source_file`, `_ingested_at`) ficam no fim da tabela.

![Schema da tabela bronze.ga4_events](docs/img/08-bq-ga4-schema.png)

**Conferência dos números direto no BigQuery:** os mesmos do DuckDB, lendo 200 KB.

![Consulta de conferência no BigQuery](docs/img/09-bq-consulta.png)

- `dbt build --target bigquery` cria os datasets `silver` e `gold` no projeto do `GCP_PROJECT`; a Bronze carrega com `load_bronze.py --target bigquery`.
- **Sandbox:** com `EDU_BQ_SANDBOX=1`, a carga recria a tabela do lote com `CREATE OR REPLACE TABLE` (o Sandbox não aceita DML) e os modelos do GA4 ficam sem partição (o Sandbox expira partições com mais de 60 dias). Num projeto com faturamento, a carga volta a substituir só o lote e as tabelas voltam a ser particionadas.
- Três ajustes que só o BigQuery real mostrou: Parquet carregado com inferência de listas (senão `event_params` vira `list.element` e o `UNNEST` falha), `CAST` sem precisão (`numeric`, não `decimal(18,2)`) e `WHERE` sempre com `FROM`.
- O GA4 é lido como no export real: `event_params` é `ARRAY<STRUCT>` e cada parâmetro sai com `UNNEST`.
- `slv_ga4_events` e `fct_ga4_sessoes_dia` são particionadas por data e clusterizadas, para cobrar só os bytes do período consultado.
- O CI compila o projeto inteiro para o BigQuery e valida a sintaxe dos 79 SQL no dialeto BigQuery, sem precisar de conta. Detalhes em [docs/bigquery.md](docs/bigquery.md).

## Power BI (PBIP / TMDL)

- Modelo em **TMDL** e relatório em **PBIR**, gerados por [`scripts/build_pbip.py`](scripts/build_pbip.py) a partir do schema real da Gold: nenhuma coluna referenciada que não exista.
- **128 medidas** em 10 pastas, todas com descrição: indicadores de negócio, comparativos, comparação de cada KPI, narrativa, resumo e ações.
- **Cada número diz se é bom ou ruim:** embaixo de cada KPI, a variação contra o período anterior ou o ano anterior, com seta, em verde quando melhora e vermelho quando piora (a cor se inverte em evasão, atraso e inadimplência).
- **Resumo interativo e ações sugeridas:** um parágrafo que muda com os filtros ("No período, a escola fez 814 matrículas, 87% da meta...") e até 3 ações por página escolhidas por regra ("Rever o boleto com 1ª parcela em 30 dias: 49% de atraso").
- **Storytelling:** cada página responde perguntas de negócio ("Quais sinais aparecem antes da evasão?"), e o título de cada visual é uma medida que escreve o achado. Fundos desenhados por script, visuais transparentes por cima.
- **17 relacionamentos** muitos-para-um, filtro em uma direção, calendário marcado como tabela de datas.
- lineageTags determinísticos: rodar o gerador de novo não gera diff no Git.
- 3 páginas: Visão geral, Permanência e evasão, Captação e mídia. Como abrir e como o layout funciona em [powerbi/README.md](powerbi/README.md).

## Como trabalho

- **Git:** branch por item do backlog e commit com a chave (`EDU-12: um cupom por candidato`).
- **Backlog no formato Jira:** épicos, histórias com critério de aceite e definição de pronto em [docs/backlog.md](docs/backlog.md).
- **IA no desenvolvimento:** usei um assistente de IA em algumas partes (código repetitivo, documentação e revisão), sempre dentro das regras do projeto: camadas, testes antes de publicar, dialeto em macro, nada de regra de negócio em DAX. Arquitetura, modelagem, revisão, testes e decisões são minhas.

## Como reproduzir

Pré-requisito: [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/DanielResende23/edu-analytics-medallion.git
cd edu-analytics-medallion
uv sync
uv run python scripts/generate_landing_data.py         # landing zone fictícia (seed fixa)
uv run python scripts/run_pipeline.py --batch-date 2026-10-31   # mesmas etapas do DAG, ~1 min
uv run python scripts/build_pbip.py                    # gera o PBIP a partir da Gold
uv run python scripts/make_charts.py                   # gráficos do README
uv run pytest -q
```

No BigQuery: `uv sync --group bigquery`, `gcloud auth application-default login`, `GCP_PROJECT=<seu-projeto>`, `EDU_BQ_SANDBOX=1` se for o Sandbox gratuito, e `uv run --group bigquery python scripts/run_pipeline.py --target bigquery`.

## Estrutura

```
data/landing/        arquivos brutos gerados (fora do Git)
scripts/             geração, carga da Bronze, runner, exportação, PBIP, gráficos
pipeline/steps.py    etapas do pipeline (usadas pelo DAG e pelo runner)
dags/                DAG do Airflow
dbt/                 modelos silver e gold, macros de dialeto, testes, seeds
powerbi/             PBIP (TMDL + PBIR) e tema
docs/                decisões (ADR), backlog, BigQuery, imagens
.github/workflows/   CI: pipeline DuckDB, SQL do BigQuery, DAG do Airflow
```

## Limitações

- Os dados são sintéticos; os padrões (sinais de risco, efeito do boleto) foram colocados no gerador para a análise ter o que encontrar.
- No BigQuery o projeto rodou no Sandbox gratuito; o CI continua validando o SQL do BigQuery por compilação e sintaxe, sem conta (a execução real é manual).
- O Airflow não roda nativamente no Windows; localmente o runner executa as mesmas etapas, e o DAG é testado no CI (Linux).
- Inspirado num projeto real, mas a estrutura das fontes foi simplificada.

## Licença

MIT. Dados fictícios.
