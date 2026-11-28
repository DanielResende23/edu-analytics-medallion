select
    curso_id,
    nome_curso,
    area,
    nivel,
    duracao_meses,
    mensalidade_tabela
from {{ ref('slv_erp_cursos') }}
