# Backlog (formato Jira)

Cada item tem chave, critério de aceite e definição de pronto. Branch e commit levam a chave (`EDU-12: ...`).

**Definição de pronto (vale para todos):** modelo com descrição no YAML, testes passando no `dbt build`, CI verde, ADR quando houver decisão, README atualizado se mudou número ou arquitetura.

## EDU-1 · Épico: Fundação do Data Lake

| Chave | História | Critério de aceite | Status |
|---|---|---|---|
| EDU-2 | Como engenharia, quero carregar a landing zone na Bronze com metadados de carga | 11 tabelas com `_batch_date`, `_source_file`, `_ingested_at`; rodar o mesmo lote duas vezes não duplica | Pronto |
| EDU-3 | Como engenharia, quero o mesmo dbt rodando em DuckDB e BigQuery | `dbt build` no DuckDB e `dbt compile --target bigquery` sem erro; sintaxe validada no dialeto BigQuery | Pronto |
| EDU-4 | Como engenharia, quero alerta quando a Bronze ficar desatualizada | `dbt source freshness` alerta com 26 h e falha com 50 h | Pronto |

## EDU-5 · Épico: Silver confiável

| Chave | História | Critério de aceite | Status |
|---|---|---|---|
| EDU-6 | Como analista, quero o canal padronizado a partir da UTM | 19 grafias mapeadas para 5 canais por seed; nenhum lead com canal "Não mapeado" | Pronto |
| EDU-7 | Como dono do ERP, quero ver as matrículas inválidas e o motivo | Linhas reprovadas em `slv_quarentena_matriculas` com motivo; Bronze = Silver + quarentena | Pronto |
| EDU-8 | Como analista de marketing, quero o GA4 sem as cópias da sincronização | Sessões da Gold iguais às sessões distintas das linhas válidas da Bronze | Pronto |

## EDU-9 · Épico: Gold e indicadores

| Chave | História | Critério de aceite | Status |
|---|---|---|---|
| EDU-10 | Como diretoria, quero matrículas, meta e atingimento por mês e área | `fct_matriculas` e `fct_metas` com testes de grão e integridade | Pronto |
| EDU-11 | Como comercial, quero o funil de lead a matrícula por canal | `fct_leads` com flags; funil monotônico em todos os meses | Pronto |
| EDU-12 | Como comercial, quero que candidato com dois cupons conte uma venda | Um cupom por candidato; Gold = Silver em matrículas (ADR 0003) | Pronto |
| EDU-13 | Como retenção, quero saber quem está em risco de evasão no 1º mês | Flags de atraso na 1ª parcela e baixo engajamento no AVA; evasão em 6 meses por combinação de sinais | Pronto |
| EDU-14 | Como diretoria, quero comparar a retenção das safras | `fct_permanencia_mensal` com grão matrícula × mês; curva por safra | Pronto |
| EDU-15 | Como financeiro, quero a inadimplência na data de corte | Títulos vencidos há mais de 30 dias e não pagos; faturado Gold = Silver | Pronto |

## EDU-16 · Épico: Orquestração e entrega

| Chave | História | Critério de aceite | Status |
|---|---|---|---|
| EDU-17 | Como engenharia, quero o pipeline diário no Airflow | DAG com retry, backfill por `ds` e target por Variable; `airflow dags test` verde no CI | Em validação (CI configurado; aguarda o primeiro push) |
| EDU-18 | Como BI, quero o modelo semântico versionado em PBIP/TMDL | Modelo gerado a partir do schema da Gold; 31 medidas com descrição e formato | Pronto |
| EDU-19 | Como diretoria, quero 3 páginas: visão geral, permanência, captação | Relatório PBIR abrindo no Power BI Desktop com dados da Gold | Em validação (TMDL validado; falta abrir no Desktop) |

## Próximos

| Chave | História | Observação |
|---|---|---|
| EDU-20 | Carga incremental da Bronze com `MERGE` por data de alteração | Hoje cada lote é um snapshot completo |
| EDU-21 | RLS por área no modelo semântico (coordenador vê só a própria área) | Depende do cadastro de coordenadores |
| EDU-22 | Score de risco de evasão com regressão logística sobre os sinais da Gold | Os dois sinais já explicam boa parte; medir ganho antes |
