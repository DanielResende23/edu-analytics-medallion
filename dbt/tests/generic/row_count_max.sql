{#- Falha (ou alerta, conforme a severidade) quando o modelo tem mais de max_rows linhas. -#}
{% test row_count_max(model, max_rows) %}
    select count(*) as qtd_linhas
    from {{ model }}
    having count(*) > {{ max_rows }}
{% endtest %}
