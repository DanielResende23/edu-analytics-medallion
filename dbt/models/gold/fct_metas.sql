select
    mes,
    area,
    meta_matriculas,
    meta_receita
from {{ ref('slv_metas_comerciais') }}
