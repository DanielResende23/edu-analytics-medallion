-- Snapshot periódico de permanência: uma linha por matrícula e mês desde o ingresso (0 = mês da matrícula).
-- Base da curva de retenção por safra: % de alunos ativos no mês N.
with mat as (
    select * from {{ ref('fct_matriculas') }}
    where fl_venda_liquida
),

meses as (
    {{ int_series(18) }}
)

select
    m.matricula_id,
    m.curso_id,
    m.safra,
    m.canal,
    meses.n                                                                   as mes_desde_ingresso,
    cast({{ dbt.dateadd('month', 'meses.n', 'm.data_matricula') }} as date)   as data_referencia,
    not (m.fl_evasao and m.meses_ate_evasao <= meses.n)                       as fl_ativo,
    m.fl_evasao and m.meses_ate_evasao = meses.n                              as fl_evadiu_no_mes
from mat as m
inner join {{ ref('dim_curso') }} as c on m.curso_id = c.curso_id
cross join meses
where meses.n <= c.duracao_meses
  and cast({{ dbt.dateadd('month', 'meses.n', 'm.data_matricula') }} as date) <= date '{{ var("as_of_date") }}'
