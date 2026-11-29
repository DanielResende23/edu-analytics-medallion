with src as (
    {{ latest_batch(source('bronze', 'crm_opportunities')) }}
)

select
    cast(Id as string)                         as oportunidade_id,
    cast(Lead__c as string)                    as lead_id,
    {{ parse_iso_ts('CreatedDate') }}          as criada_em,
    trim(StageName)                            as etapa,
    trim(StageName) = 'Fechada ganha'          as fl_ganha,
    upper(trim(Curso__c))                      as curso_id,
    cast(Amount as numeric)                    as valor_mensal_proposto  -- sem precisão no CAST: o BigQuery não aceita
from src
