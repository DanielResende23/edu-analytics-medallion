-- Áreas de conhecimento. Liga cursos e metas (a meta é por área, não por curso).
select distinct area from {{ ref('slv_erp_cursos') }}
