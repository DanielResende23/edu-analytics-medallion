-- Um cupom por candidato: o registrado por último (ADR 0003).
-- Desde set/2026 o ERP permite mais de um cupom por candidato; um join direto com a
-- tabela de cupons gera uma linha de venda por cupom e infla as matrículas.
with src as (
    {{ latest_batch(source('bronze', 'erp_candidato_cupom')) }}
)

select
    trim(CAND_ID)                                   as candidato_id,
    upper(trim(COD_CUPOM))                          as cupom,
    {{ parse_datetime_br('DATA_HORA_INC') }}        as incluido_em,
    count(*) over (partition by trim(CAND_ID))      as qtd_cupons_do_candidato
from src
where true  -- o BigQuery exige WHERE, GROUP BY ou HAVING junto com QUALIFY
qualify row_number() over (
    partition by trim(CAND_ID)
    order by {{ parse_datetime_br('DATA_HORA_INC') }} desc, upper(trim(COD_CUPOM)) desc
) = 1
