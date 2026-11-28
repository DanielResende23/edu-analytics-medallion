with src as (
    {{ latest_batch(source('bronze', 'erp_cursos')) }}
)

select
    upper(trim(CURS_ID))                       as curso_id,
    trim(NM_CURSO)                             as nome_curso,
    trim(DS_AREA)                              as area,
    trim(DS_NIVEL)                             as nivel,
    {{ safe_int('NR_DURACAO_MESES') }}         as duracao_meses,
    {{ parse_decimal_br('VL_MENSALIDADE') }}   as mensalidade_tabela
from src
