-- Matrículas tipadas com o motivo de reprovação de cada linha (vazio = linha válida).
-- Daqui saem slv_erp_matriculas (válidas) e slv_quarentena_matriculas (reprovadas).
{{ config(materialized='view') }}

with src as (
    {{ latest_batch(source('bronze', 'erp_matriculas')) }}
),

typed as (
    select
        trim(src.ALUN_MATRICULA)                     as matricula_id,
        trim(src.CAND_ID)                            as candidato_id,
        upper(trim(src.CURS_ID))                     as curso_id,
        src.DT_MATRICULA                             as data_matricula_raw,
        {{ parse_date_br('src.DT_MATRICULA') }}      as data_matricula,
        upper(trim(src.ST_MATRICULA))                as cod_status,
        {{ parse_date_br('src.DT_STATUS') }}         as data_status,
        src.VL_MENSALIDADE                           as valor_raw,
        {{ parse_decimal_br('src.VL_MENSALIDADE') }} as valor_mensalidade,
        trim(src.DS_FORMA_PAGAMENTO)                 as forma_pagamento
    from src
)

select
    t.*,
    case
        when t.data_matricula is null then 'data_matricula inválida: ' || coalesce(t.data_matricula_raw, '(vazia)')
        when c.curso_id is null then 'curso inexistente: ' || coalesce(t.curso_id, '(vazio)')
        when s.cod_status is null then 'status desconhecido: ' || coalesce(t.cod_status, '(vazio)')
        when t.valor_mensalidade is null then 'valor_mensalidade vazio ou inválido'
    end as motivo_reprovacao
from typed as t
left join {{ ref('slv_erp_cursos') }} as c on t.curso_id = c.curso_id
left join {{ ref('map_status_matricula') }} as s on t.cod_status = s.cod_status
