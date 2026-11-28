with src as (
    {{ latest_batch(source('bronze', 'ava_atividade_semanal')) }}
)

select
    trim(matricula)                              as matricula_id,
    cast(semana_inicio as date)                  as semana_inicio,
    {{ safe_int('minutos') }}                    as minutos,
    {{ safe_int('atividades_entregues') }}       as atividades_entregues
from src
