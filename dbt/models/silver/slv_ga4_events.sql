-- Eventos do GA4 achatados. Descarta as cópias gravadas pela sincronização (event_date nulo).
-- A sessão é user_pseudo_id + ga_session_id: o ga_session_id sozinho se repete entre usuários.
{{ config(
    partition_by={'field': 'data_evento', 'data_type': 'date'} if target.type == 'bigquery' and env_var('EDU_BQ_SANDBOX', '0') != '1' else none,
    cluster_by=['event_name'] if target.type == 'bigquery' and env_var('EDU_BQ_SANDBOX', '0') != '1' else none
) }}

with src as (
    {{ latest_batch(source('bronze', 'ga4_events')) }}
)

select
    {{ parse_yyyymmdd('event_date') }}                                  as data_evento,
    {{ micros_to_ts('event_timestamp') }}                               as evento_em,
    event_name,
    user_pseudo_id,
    {{ ga4_param('ga_session_id', 'int_value') }}                       as ga_session_id,
    user_pseudo_id || '-' || cast({{ ga4_param('ga_session_id', 'int_value') }} as string) as sessao_id,
    {{ ga4_param('page_location') }}                                    as page_location,
    {{ ga4_param('session_engaged') }} = '1'                            as fl_sessao_engajada,
    traffic_source.source                                               as origem,
    traffic_source.medium                                               as midia,
    traffic_source.name                                                 as campanha,
    device.category                                                     as dispositivo,
    geo.region                                                          as regiao
from src
where event_date is not null
