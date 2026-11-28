{#-
    Macros portáveis: o mesmo modelo roda no DuckDB (local e CI) e no BigQuery.
    Cada macro despacha para a implementação do adapter ativo (default__ = DuckDB).
-#}

{# dd/mm/aaaa (ERP) -> DATE; valor inválido vira nulo e a linha vai para a quarentena #}
{% macro parse_date_br(col) %}{{ return(adapter.dispatch('parse_date_br')(col)) }}{% endmacro %}
{% macro default__parse_date_br(col) %}cast(try_strptime({{ col }}, '%d/%m/%Y') as date){% endmacro %}
{% macro bigquery__parse_date_br(col) %}safe.parse_date('%d/%m/%Y', {{ col }}){% endmacro %}

{# dd/mm/aaaa hh:mm:ss -> TIMESTAMP #}
{% macro parse_datetime_br(col) %}{{ return(adapter.dispatch('parse_datetime_br')(col)) }}{% endmacro %}
{% macro default__parse_datetime_br(col) %}try_strptime({{ col }}, '%d/%m/%Y %H:%M:%S'){% endmacro %}
{% macro bigquery__parse_datetime_br(col) %}safe.parse_datetime('%d/%m/%Y %H:%M:%S', {{ col }}){% endmacro %}

{# aaaa-mm-ddThh:mm:ss.000+0000 (CRM, UTC) -> TIMESTAMP sem fuso #}
{% macro parse_iso_ts(col) %}{{ return(adapter.dispatch('parse_iso_ts')(col)) }}{% endmacro %}
{% macro default__parse_iso_ts(col) %}try_cast(replace(substr({{ col }}, 1, 19), 'T', ' ') as timestamp){% endmacro %}
{% macro bigquery__parse_iso_ts(col) %}safe_cast(replace(substr({{ col }}, 1, 19), 'T', ' ') as datetime){% endmacro %}

{# aaaammdd (GA4) -> DATE #}
{% macro parse_yyyymmdd(col) %}{{ return(adapter.dispatch('parse_yyyymmdd')(col)) }}{% endmacro %}
{% macro default__parse_yyyymmdd(col) %}cast(try_strptime({{ col }}, '%Y%m%d') as date){% endmacro %}
{% macro bigquery__parse_yyyymmdd(col) %}safe.parse_date('%Y%m%d', {{ col }}){% endmacro %}

{# 1.234,56 -> 1234.56 #}
{% macro parse_decimal_br(col) %}{{ return(adapter.dispatch('parse_decimal_br')(col)) }}{% endmacro %}
{% macro default__parse_decimal_br(col) %}try_cast(replace(replace(nullif(trim({{ col }}), ''), '.', ''), ',', '.') as decimal(18, 2)){% endmacro %}
{% macro bigquery__parse_decimal_br(col) %}safe_cast(replace(replace(nullif(trim({{ col }}), ''), '.', ''), ',', '.') as numeric){% endmacro %}

{# cast tolerante para inteiro #}
{% macro safe_int(col) %}{{ return(adapter.dispatch('safe_int')(col)) }}{% endmacro %}
{% macro default__safe_int(col) %}try_cast({{ col }} as bigint){% endmacro %}
{% macro bigquery__safe_int(col) %}safe_cast({{ col }} as int64){% endmacro %}

{# microssegundos desde a época (GA4 event_timestamp) -> TIMESTAMP #}
{% macro micros_to_ts(col) %}{{ return(adapter.dispatch('micros_to_ts')(col)) }}{% endmacro %}
{% macro default__micros_to_ts(col) %}make_timestamp({{ col }}){% endmacro %}
{% macro bigquery__micros_to_ts(col) %}datetime(timestamp_micros({{ col }})){% endmacro %}

{# event_params do GA4: no BigQuery é ARRAY<STRUCT>, lido com UNNEST; no DuckDB, LIST de STRUCT #}
{% macro ga4_param(key, value_type='string_value') %}{{ return(adapter.dispatch('ga4_param')(key, value_type)) }}{% endmacro %}
{% macro default__ga4_param(key, value_type) %}(list_filter(event_params, lambda p: p.key = '{{ key }}')[1]).value.{{ value_type }}{% endmacro %}
{% macro bigquery__ga4_param(key, value_type) %}(select p.value.{{ value_type }} from unnest(event_params) as p where p.key = '{{ key }}' limit 1){% endmacro %}

{# hash inteiro para contagem distinta barata no Power BI #}
{% macro hash_int(col) %}{{ return(adapter.dispatch('hash_int')(col)) }}{% endmacro %}
{% macro default__hash_int(col) %}cast(hash({{ col }}) % 9007199254740991 as bigint){% endmacro %}
{% macro bigquery__hash_int(col) %}farm_fingerprint({{ col }}){% endmacro %}

{# série de datas [start, end] #}
{% macro date_series(start_date, end_date) %}{{ return(adapter.dispatch('date_series')(start_date, end_date)) }}{% endmacro %}
{% macro default__date_series(start_date, end_date) %}
    select cast(d as date) as data from range(date '{{ start_date }}', date '{{ end_date }}' + interval 1 day, interval 1 day) as t(d)
{% endmacro %}
{% macro bigquery__date_series(start_date, end_date) %}
    select data from unnest(generate_date_array(date '{{ start_date }}', date '{{ end_date }}')) as data
{% endmacro %}

{# série de inteiros 0..n, coluna n #}
{% macro int_series(n) %}{{ return(adapter.dispatch('int_series')(n)) }}{% endmacro %}
{% macro default__int_series(n) %}select cast(unnest(range(0, {{ n }} + 1)) as bigint) as n{% endmacro %}
{% macro bigquery__int_series(n) %}select n from unnest(generate_array(0, {{ n }})) as n{% endmacro %}

{# divisão que devolve nulo quando o denominador é zero #}
{% macro safe_divide(num, den) %}case when {{ den }} = 0 or {{ den }} is null then null else ({{ num }}) * 1.0 / ({{ den }}) end{% endmacro %}

{# último lote carregado na Bronze (a Bronze guarda um snapshot por lote) #}
{% macro latest_batch(relation) %}
    select * from {{ relation }}
    where _batch_date = (select max(_batch_date) from {{ relation }})
{% endmacro %}

{# texto limpo para comparação: minúsculas, sem espaços nas pontas, vazio vira nulo #}
{% macro clean_text(col) %}nullif(lower(trim({{ col }})), ''){% endmacro %}
