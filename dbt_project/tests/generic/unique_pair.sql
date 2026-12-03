{% test unique_pair(model, col_a, col_b) %}
select {{ col_a }}, {{ col_b }}, count(*) from {{ model }}
group by 1, 2 having count(*) > 1
{% endtest %}
