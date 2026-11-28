-- Em cada mês, cada etapa do funil é no máximo igual à anterior:
-- leads >= qualificados >= oportunidades >= matrículas.
with mes as (
    select
        {{ dbt.date_trunc('month', 'data_entrada') }}                 as mes,
        count(*)                                                      as leads,
        sum(case when fl_qualificado then 1 else 0 end)               as qualificados,
        sum(case when fl_oportunidade then 1 else 0 end)              as oportunidades,
        sum(case when fl_matricula then 1 else 0 end)                 as matriculas
    from {{ ref('fct_leads') }}
    group by 1
)
select * from mes
where not (leads >= qualificados and qualificados >= oportunidades and oportunidades >= matriculas)
