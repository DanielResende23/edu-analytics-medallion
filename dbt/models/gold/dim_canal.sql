-- Canais de aquisição: os do mapa de UTM mais os que não vêm de lead.
select distinct canal, tipo_canal from {{ ref('map_canal_utm') }}
union all select 'Checkout direto', 'Próprio'
union all select 'Direto', 'Orgânico'
union all select 'Não mapeado', 'Não mapeado'
