with src as (
    {{ latest_batch(source('bronze', 'metas_comerciais')) }}
)

select
    {{ parse_date_br("'01/' || src.Mes") }}        as mes,
    trim(src.Area)                                 as area,
    {{ safe_int('src.Meta_Matriculas') }}          as meta_matriculas,
    {{ parse_decimal_br('src.Meta_Receita') }}     as meta_receita
from src
