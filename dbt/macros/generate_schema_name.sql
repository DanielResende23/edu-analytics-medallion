{#- Usa o schema configurado como nome final (silver, gold), sem prefixo do target.
    No BigQuery, cada camada vira um dataset: bronze, silver, gold. -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}
