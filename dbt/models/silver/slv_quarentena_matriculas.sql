-- Linhas reprovadas não somem: ficam aqui com o motivo, para o time do ERP corrigir na origem.
select
    matricula_id,
    candidato_id,
    curso_id,
    data_matricula_raw,
    cod_status,
    valor_raw,
    motivo_reprovacao,
    {{ dbt.current_timestamp() }} as detectado_em
from {{ ref('slv_erp_matriculas__validacao') }}
where motivo_reprovacao is not null
