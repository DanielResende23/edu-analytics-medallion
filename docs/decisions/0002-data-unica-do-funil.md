# 0002 · Data única para todas as etapas do funil

- **Status:** aceita
- **Data:** 2026-11-28

## Contexto

O lead tem duas datas no CRM: a de criação e a da última reentrada (quando a mesma pessoa volta semanas depois). Num modelo anterior, as etapas de lead e qualificação usavam uma data e a matrícula usava outra. A conversão por mês passava de 100% em alguns meses e ninguém confiava no funil.

## Decisão

Todas as etapas do funil (`fct_leads`) usam a **data de entrada**: a última reentrada, ou a criação quando não houver reentrada. A regra fica na Silver (`slv_crm_leads.data_entrada`) e a Gold só a usa.

## Consequências

- O funil de um mês mostra o que aconteceu com os leads que entraram naquele mês (visão de coorte).
- A matrícula aparece no mês de entrada do lead, não no mês da matrícula. Para "matrículas do mês" use `fct_matriculas` (data da matrícula).
- O teste `assert_funil_monotonico` garante que nenhuma etapa supera a anterior em nenhum mês.
