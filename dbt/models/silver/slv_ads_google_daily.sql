with src as (
    {{ latest_batch(source('bronze', 'ads_google_campaign_daily')) }}
)

select
    cast(segments_date as date)                                  as data,
    lower(trim(campaign_name))                                   as campanha,
    -- campanhas de captação seguem o padrão <curso>-captacao
    case when lower(campaign_name) like 'c__-captacao' then upper(substr(campaign_name, 1, 3)) end as curso_id,
    {{ safe_int('metrics_cost_micros') }} / 1000000.0            as custo,
    {{ safe_int('metrics_impressions') }}                        as impressoes,
    {{ safe_int('metrics_clicks') }}                             as cliques,
    {{ safe_int('metrics_conversions') }}                        as conversoes_plataforma
from src
