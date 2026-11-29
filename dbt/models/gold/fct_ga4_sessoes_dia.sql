-- GA4 no grão que o relatório usa: dia x canal x dispositivo x região, com o funil do site.
-- Eventos brutos não vão para o Power BI (ADR 0004).
{{ config(
    partition_by={'field': 'data', 'data_type': 'date'} if target.type == 'bigquery' and env_var('EDU_BQ_SANDBOX', '0') != '1' else none,
    cluster_by=['canal'] if target.type == 'bigquery' and env_var('EDU_BQ_SANDBOX', '0') != '1' else none
) }}

with sessao as (
    select
        sessao_id,
        min(data_evento)                                                           as data,
        min(origem)                                                                as origem,
        min(dispositivo)                                                           as dispositivo,
        min(regiao)                                                                as regiao,
        max(case when fl_sessao_engajada then 1 else 0 end)                        as engajada,
        max(case when event_name = 'view_item' then 1 else 0 end)                  as viu_curso,
        max(case when event_name = 'generate_lead' then 1 else 0 end)              as gerou_lead,
        max(case when event_name = 'begin_checkout' then 1 else 0 end)             as iniciou_checkout,
        max(case when event_name = 'purchase' then 1 else 0 end)                   as comprou
    from {{ ref('slv_ga4_events') }}
    group by sessao_id
)

select
    s.data,
    coalesce(m.canal, case when s.origem = '(direct)' then 'Direto' else 'Não mapeado' end) as canal,
    s.dispositivo,
    s.regiao,
    cast(count(*) as bigint)    as sessoes,
    cast(sum(s.engajada) as bigint)             as sessoes_engajadas,
    cast(sum(s.viu_curso) as bigint)            as sessoes_viu_curso,
    cast(sum(s.gerou_lead) as bigint)           as sessoes_lead,
    cast(sum(s.iniciou_checkout) as bigint)     as sessoes_checkout,
    cast(sum(s.comprou) as bigint)              as sessoes_compra
from sessao as s
left join {{ ref('map_canal_utm') }} as m on s.origem = m.utm_source
group by 1, 2, 3, 4
