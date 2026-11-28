-- Fato do funil comercial: uma linha por lead, com as flags de cada etapa já calculadas.
-- Data do funil = data de entrada (última reentrada do lead) em todas as etapas (ADR 0002).
with opp as (
    select
        lead_id,
        max(case when fl_ganha then 1 else 0 end) = 1    as fl_ganha,
        min(criada_em)                                   as primeira_oportunidade_em
    from {{ ref('slv_crm_opportunities') }}
    group by lead_id
),

venda as (
    select
        o.lead_id,
        min(m.data_matricula)                            as data_matricula
    from {{ ref('fct_matriculas') }} as m
    inner join {{ ref('slv_crm_opportunities') }} as o on m.oportunidade_id = o.oportunidade_id
    where m.fl_venda_liquida
    group by o.lead_id
)

select
    l.lead_id,
    l.data_entrada,
    l.criado_em,
    l.canal,
    l.curso_id,
    l.consultor_id,
    l.status_lead,
    l.motivo_desqualificacao,
    l.fl_primeiro_lead_da_pessoa                           as fl_lead_unico,
    l.status_lead = 'Qualificado'                          as fl_qualificado,
    opp.lead_id is not null                                as fl_oportunidade,
    v.lead_id is not null                                  as fl_matricula,
    v.data_matricula,
    case when v.lead_id is not null then {{ dbt.datediff('l.data_entrada', 'v.data_matricula', 'day') }} end as dias_ate_matricula
from {{ ref('slv_crm_leads') }} as l
left join opp on l.lead_id = opp.lead_id
left join venda as v on l.lead_id = v.lead_id
