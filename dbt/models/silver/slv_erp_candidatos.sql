with src as (
    {{ latest_batch(source('bronze', 'erp_candidatos')) }}
)

select
    trim(CAND_ID)                              as candidato_id,
    {{ clean_text('EMAIL') }}                  as email,
    nullif(trim(ID_OPORTUNIDADE_CRM), '')      as oportunidade_id,
    {{ parse_date_br('DT_INSCRICAO') }}        as data_inscricao
from src
