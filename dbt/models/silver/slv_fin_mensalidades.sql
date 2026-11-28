with src as (
    {{ latest_batch(source('bronze', 'fin_mensalidades')) }}
)

select
    trim(ID_TITULO)                              as titulo_id,
    trim(ALUN_MATRICULA)                         as matricula_id,
    {{ safe_int('NR_PARCELA') }}                 as parcela,
    {{ parse_date_br('DT_VENCIMENTO') }}         as data_vencimento,
    {{ parse_decimal_br('VL_TITULO') }}          as valor,
    {{ parse_date_br('DT_PAGAMENTO') }}          as data_pagamento
from src
