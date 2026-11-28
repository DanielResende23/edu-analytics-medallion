-- Leads tipados, com canal padronizado e consolidação por pessoa (mesmo e-mail).
with src as (
    {{ latest_batch(source('bronze', 'crm_leads')) }}
),

typed as (
    select
        cast(src.Id as string)                                   as lead_id,
        {{ parse_iso_ts('src.CreatedDate') }}                    as criado_em,
        {{ parse_iso_ts('src.Data_Ultima_Reentrada__c') }}       as reentrada_em,
        {{ clean_text('src.Email') }}                            as email,
        {{ clean_text('src.UTM_Source__c') }}                    as utm_source,
        {{ clean_text('src.UTM_Medium__c') }}                    as utm_medium,
        {{ clean_text('src.UTM_Campaign__c') }}                  as utm_campaign,
        trim(src.Produto_Interesse__c)                           as produto_interesse_raw,
        trim(src.Status)                                         as status_lead,
        nullif(trim(src.Motivo_Desqualificacao__c), '')          as motivo_desqualificacao,
        trim(src.OwnerId)                                        as consultor_id
    from src
)

select
    t.lead_id,
    t.criado_em,
    -- regra única de data do funil: a última entrada do lead (ADR 0002)
    coalesce(t.reentrada_em, t.criado_em)                        as entrada_em,
    cast(coalesce(t.reentrada_em, t.criado_em) as date)          as data_entrada,
    t.email,
    t.utm_source,
    t.utm_medium,
    t.utm_campaign,
    coalesce(m.canal, case when t.utm_source is null then 'Orgânico' else 'Não mapeado' end) as canal,
    coalesce(m.tipo_canal, case when t.utm_source is null then 'Orgânico' else 'Não mapeado' end) as tipo_canal,
    -- o CRM às vezes grava o nome do curso em vez do código
    coalesce(c_id.curso_id, c_nome.curso_id, upper(t.produto_interesse_raw)) as curso_id,
    t.status_lead,
    t.motivo_desqualificacao,
    t.consultor_id,
    row_number() over (partition by t.email order by t.criado_em, t.lead_id) = 1 as fl_primeiro_lead_da_pessoa
from typed as t
left join {{ ref('map_canal_utm') }} as m
    on t.utm_source = m.utm_source
-- duas junções por igualdade (o BigQuery não aceita OR/IN no ON de um LEFT JOIN)
left join {{ ref('slv_erp_cursos') }} as c_id
    on upper(t.produto_interesse_raw) = upper(c_id.curso_id)
left join {{ ref('slv_erp_cursos') }} as c_nome
    on upper(t.produto_interesse_raw) = upper(c_nome.nome_curso)
