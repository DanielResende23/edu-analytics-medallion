-- Calendário com período letivo (semestre acadêmico: jan-jun = .1, jul-dez = .2).
with d as (
    {{ date_series('2025-01-01', '2026-12-31') }}
)

select
    data,
    cast(extract(year from data) as bigint)                                  as ano,
    cast(extract(month from data) as bigint)                                 as mes,
    cast({{ dbt.date_trunc('month', 'data') }} as date)                      as inicio_mes,
    cast(extract(year from data) as bigint) * 100 + cast(extract(month from data) as bigint) as ano_mes_num,
    case cast(extract(month from data) as bigint)
        when 1 then 'jan' when 2 then 'fev' when 3 then 'mar' when 4 then 'abr' when 5 then 'mai' when 6 then 'jun'
        when 7 then 'jul' when 8 then 'ago' when 9 then 'set' when 10 then 'out' when 11 then 'nov' else 'dez'
    end || '/' || substr(cast(extract(year from data) as string), 3, 2)       as mes_ano,
    cast(extract(year from data) as string) || '.' ||
        case when extract(month from data) <= 6 then '1' else '2' end         as periodo_letivo,
    case when extract(month from data) <= 6 then 1 else 2 end                 as semestre,
    data <= date '{{ var("as_of_date") }}'                                    as fl_ate_data_corte
from d
