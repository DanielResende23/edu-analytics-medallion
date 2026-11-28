# 0004 · GA4: descartar cópias e modelar pelo grão do relatório

- **Status:** aceita
- **Data:** 2026-11-28

## Contexto

- A sincronização do export do GA4 gravou, entre dez/2025 e mai/2026, cópias dos eventos com `event_date` nulo (455 mil linhas, 34% da tabela).
- O `ga_session_id` sozinho se repete entre usuários.
- Levar evento bruto para o Power BI deixa o modelo pesado e o refresh lento, e contar sessão sobre evento é fácil de errar.

## Decisão

1. A Silver (`slv_ga4_events`) descarta `event_date` nulo e achata o `event_params` (no BigQuery com `UNNEST`).
2. A sessão é `user_pseudo_id + ga_session_id`.
3. A Gold entrega tabelas no grão que o relatório usa: `fct_ga4_sessoes_dia` (dia × canal × dispositivo × região, com o funil do site) e `fct_ga4_usuarios_dia` (dia × usuário em hash inteiro, para `DISTINCTCOUNT` barato).
4. No BigQuery, as duas tabelas grandes são particionadas por data e clusterizadas.

## Consequências

- O teste `assert_ga4_sem_copias` compara as sessões da Gold com as sessões distintas das linhas válidas da Bronze.
- A correção da sincronização continua sendo da engenharia de dados; a Silver protege o número até lá.
