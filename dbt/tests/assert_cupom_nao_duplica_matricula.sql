-- Candidato com mais de um cupom não pode gerar mais de uma venda (ADR 0003).
-- A Gold tem que ter exatamente as matrículas válidas da Silver, nem uma a mais.
-- (com FROM explícito: o BigQuery não aceita WHERE numa consulta sem FROM)
with gold as (
    select count(*) as qtd from {{ ref('fct_matriculas') }}
),
silver as (
    select count(*) as qtd from {{ ref('slv_erp_matriculas') }}
)
select gold.qtd as qtd_gold, silver.qtd as qtd_silver
from gold cross join silver
where gold.qtd <> silver.qtd
