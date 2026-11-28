-- As sessões da Gold vêm só das linhas válidas do GA4 (event_date preenchido).
-- Se as cópias da sincronização entrassem, as sessões seriam contadas em dobro na janela afetada.
with esperado as (
    select count(distinct user_pseudo_id || '-' || cast({{ ga4_param('ga_session_id', 'int_value') }} as string)) as sessoes
    from ({{ latest_batch(source('bronze', 'ga4_events')) }}) as b
    where event_date is not null
),
gold as (
    select sum(sessoes) as sessoes from {{ ref('fct_ga4_sessoes_dia') }}
)
select esperado.sessoes as esperado, gold.sessoes as gold
from esperado cross join gold
where esperado.sessoes <> gold.sessoes
