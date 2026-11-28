-- Fato de mensalidades: uma linha por título, com atraso e inadimplência na data de corte.
select
    t.titulo_id,
    t.matricula_id,
    m.curso_id,
    m.safra,
    t.parcela,
    t.data_vencimento,
    t.data_pagamento,
    t.valor,
    case when t.data_pagamento is not null then t.valor else 0 end            as valor_pago,
    case
        when t.data_pagamento is not null then greatest({{ dbt.datediff('t.data_vencimento', 't.data_pagamento', 'day') }}, 0)
        when t.data_vencimento < date '{{ var("as_of_date") }}'
            then {{ dbt.datediff('t.data_vencimento', "date '" ~ var('as_of_date') ~ "'", 'day') }}
        else 0
    end                                                                        as dias_atraso,
    -- inadimplente: vencido há mais de 30 dias e não pago na data de corte
    t.data_pagamento is null
        and t.data_vencimento < {{ dbt.dateadd('day', -30, "date '" ~ var('as_of_date') ~ "'") }} as fl_inadimplente
from {{ ref('slv_fin_mensalidades') }} as t
inner join {{ ref('fct_matriculas') }} as m on t.matricula_id = m.matricula_id
