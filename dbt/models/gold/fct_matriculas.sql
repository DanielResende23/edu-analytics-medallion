-- Fato de matrículas: uma linha por curso + matrícula + status.
-- Concentra as regras de negócio que, num modelo só em Power BI, acabam espalhadas em
-- colunas calculadas DAX: venda líquida, evasão, canal de origem, safra e sinais de risco.
with mat as (
    select * from {{ ref('slv_erp_matriculas') }}
),

status as (
    select * from {{ ref('map_status_matricula') }}
),

origem as (
    select
        c.candidato_id,
        coalesce(l.canal, 'Checkout direto')       as canal,
        l.lead_id,
        o.oportunidade_id
    from {{ ref('slv_erp_candidatos') }} as c
    left join {{ ref('slv_crm_opportunities') }} as o on c.oportunidade_id = o.oportunidade_id
    left join {{ ref('slv_crm_leads') }} as l on o.lead_id = l.lead_id
),

primeira_parcela as (
    select
        matricula_id,
        data_vencimento,
        data_pagamento,
        case
            when data_pagamento is not null then {{ dbt.datediff('data_vencimento', 'data_pagamento', 'day') }}
            when data_vencimento <= date '{{ var("as_of_date") }}'
                then {{ dbt.datediff('data_vencimento', "date '" ~ var('as_of_date') ~ "'", 'day') }}
        end as dias_atraso
    from {{ ref('slv_fin_mensalidades') }}
    where parcela = 1
),

ava as (
    select
        a.matricula_id,
        sum(a.minutos)               as minutos_ava_4_semanas,
        sum(a.atividades_entregues)  as atividades_4_semanas
    from {{ ref('slv_ava_atividade_semanal') }} as a
    inner join mat as m on a.matricula_id = m.matricula_id
    where a.semana_inicio < {{ dbt.dateadd('day', 28, 'm.data_matricula') }}
    group by a.matricula_id
)

select
    m.matricula_id,
    m.candidato_id,
    m.curso_id,
    m.data_matricula,
    cast(extract(year from m.data_matricula) as string) || '.' ||
        case when extract(month from m.data_matricula) <= 6 then '1' else '2' end as safra,
    m.cod_status,
    s.status,
    m.data_status,
    m.forma_pagamento,
    coalesce(o.canal, 'Checkout direto')                     as canal,
    o.lead_id,
    o.oportunidade_id,
    cp.cupom,
    coalesce(cp.qtd_cupons_do_candidato, 0)                  as qtd_cupons_do_candidato,
    m.valor_mensalidade,
    c.mensalidade_tabela,
    c.mensalidade_tabela - m.valor_mensalidade               as desconto_mensal,
    s.fl_venda_liquida and m.valor_mensalidade > 0           as fl_venda_liquida,
    s.fl_evasao,
    case when s.fl_evasao then m.data_status end             as data_evasao,
    case when s.fl_evasao then {{ dbt.datediff('m.data_matricula', 'm.data_status', 'month') }} end as meses_ate_evasao,
    pp.dias_atraso                                           as dias_atraso_1a_parcela,
    coalesce(pp.dias_atraso > 30, false)                     as fl_atraso_1a_parcela,
    coalesce(a.minutos_ava_4_semanas, 0)                     as minutos_ava_4_semanas,
    coalesce(a.atividades_4_semanas, 0)                      as atividades_4_semanas,
    coalesce(a.minutos_ava_4_semanas, 0) < 60                as fl_baixo_engajamento,
    -- combinação dos dois sinais de risco do 1º mês (para segmentar a evasão)
    case
        when coalesce(pp.dias_atraso > 30, false) and coalesce(a.minutos_ava_4_semanas, 0) < 60 then 'Os dois sinais'
        when coalesce(pp.dias_atraso > 30, false) then 'Atraso na 1ª parcela'
        when coalesce(a.minutos_ava_4_semanas, 0) < 60 then 'Pouco acesso ao AVA'
        else 'Nenhum sinal'
    end                                                      as sinal_risco,
    case
        when coalesce(pp.dias_atraso > 30, false) and coalesce(a.minutos_ava_4_semanas, 0) < 60 then 4
        when coalesce(pp.dias_atraso > 30, false) then 3
        when coalesce(a.minutos_ava_4_semanas, 0) < 60 then 2
        else 1
    end                                                      as ordem_sinal_risco
from mat as m
inner join status as s on m.cod_status = s.cod_status
inner join {{ ref('slv_erp_cursos') }} as c on m.curso_id = c.curso_id
left join origem as o on m.candidato_id = o.candidato_id
left join {{ ref('slv_erp_cupom_candidato') }} as cp on m.candidato_id = cp.candidato_id
left join primeira_parcela as pp on m.matricula_id = pp.matricula_id
left join ava as a on m.matricula_id = a.matricula_id
