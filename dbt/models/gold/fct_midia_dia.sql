select
    data,
    campanha,
    curso_id,
    'Google Ads'            as canal,
    custo,
    impressoes,
    cliques,
    conversoes_plataforma
from {{ ref('slv_ads_google_daily') }}
