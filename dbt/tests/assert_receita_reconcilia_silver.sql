-- O valor faturado na Gold é igual ao da Silver para as matrículas válidas (nenhum título perdido no join).
with silver as (
    select sum(t.valor) as valor
    from {{ ref('slv_fin_mensalidades') }} as t
    inner join {{ ref('slv_erp_matriculas') }} as m on t.matricula_id = m.matricula_id
),
gold as (
    select sum(valor) as valor from {{ ref('fct_mensalidades') }}
)
select silver.valor as silver, gold.valor as gold
from silver cross join gold
where abs(silver.valor - gold.valor) > 0.01
