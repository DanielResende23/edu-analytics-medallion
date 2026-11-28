-- Candidato com mais de um cupom não pode gerar mais de uma venda (ADR 0003).
-- A Gold tem que ter exatamente as matrículas válidas da Silver, nem uma a mais.
select
    (select count(*) from {{ ref('fct_matriculas') }})     as qtd_gold,
    (select count(*) from {{ ref('slv_erp_matriculas') }}) as qtd_silver
where (select count(*) from {{ ref('fct_matriculas') }}) <> (select count(*) from {{ ref('slv_erp_matriculas') }})
