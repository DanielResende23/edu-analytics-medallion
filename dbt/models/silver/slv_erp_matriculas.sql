-- Matrículas válidas. Uma linha por curso + matrícula + status (regra do negócio).
select
    matricula_id,
    candidato_id,
    curso_id,
    data_matricula,
    cod_status,
    data_status,
    valor_mensalidade,
    forma_pagamento
from {{ ref('slv_erp_matriculas__validacao') }}
where motivo_reprovacao is null
qualify row_number() over (partition by curso_id, matricula_id, cod_status order by data_status desc) = 1
