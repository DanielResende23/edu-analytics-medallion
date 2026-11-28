{#- Garante que a combinação de colunas é única (o grão da tabela). -#}
{% test unique_combination(model, columns) %}
    select {{ columns | join(', ') }}, count(*) as qtd
    from {{ model }}
    group by {{ columns | join(', ') }}
    having count(*) > 1
{% endtest %}
