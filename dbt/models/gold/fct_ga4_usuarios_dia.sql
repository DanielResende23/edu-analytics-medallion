-- Usuário x dia com o id em hash inteiro: DISTINCTCOUNT barato para qualquer período no Power BI.
select distinct
    data_evento                     as data,
    {{ hash_int('user_pseudo_id') }} as usuario_hash
from {{ ref('slv_ga4_events') }}
