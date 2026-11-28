-- Nenhuma matrícula some entre as camadas: Bronze (último lote) = Silver válida + quarentena.
with bronze as (
    select count(*) as qtd from ({{ latest_batch(source('bronze', 'erp_matriculas')) }}) as b
),
silver as (
    select (select count(*) from {{ ref('slv_erp_matriculas') }})
         + (select count(*) from {{ ref('slv_quarentena_matriculas') }}) as qtd
)
select bronze.qtd as qtd_bronze, silver.qtd as qtd_silver_mais_quarentena
from bronze cross join silver
where bronze.qtd <> silver.qtd
