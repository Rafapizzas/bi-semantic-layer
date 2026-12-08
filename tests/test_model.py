from __future__ import annotations

import pytest

from bisl.model import ModelError, load


def test_lumen_model_loads(model):
    assert model.fact == "fact_sales" and model.time_dimension == "month"
    assert len(model.measures) == 11 and len(model.dimensions) == 5
    assert all(m.description for m in model.measures.values())


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (
            'description = "Revenue of paid orders. Refunded and cancelled orders are excluded."',
            'description = " "',
        ),
        ('name = "gross_revenue"', 'name = "net_revenue"'),  # duplicate name
        ('kind = "ytd"', 'kind = "rolling"'),
        (
            'kind = "sum"\ncolumn = "revenue"\nfilter_column = "status"\nfilter_values = ["paid"]',
            'kind = "sum"\ncolumn = "status"\nfilter_column = "status"\nfilter_values = ["paid"]',
        ),  # sum of text
        (
            'filter_column = "status"\nfilter_values = ["paid"]\n\n[[measure]]\nname = "gross_revenue"',
            'filter_column = "ghost"\nfilter_values = ["paid"]\n\n[[measure]]\nname = "gross_revenue"',
        ),
        (
            'filter_values = ["refunded"]\n\n[[measure]]\nname = "orders"',
            'filter_values = ["a\\"; DROP TABLE x; --"]\n\n[[measure]]\nname = "orders"',
        ),
        ('numerator = "net_revenue"', 'numerator = "later_measure"'),
        (
            'base = "net_revenue"\n\n[[measure]]\nname = "net_revenue_py"',
            'base = "aov"\n\n[[measure]]\nname = "net_revenue_py"',
        ),  # non-additive base
        ('time_dimension = "month"', 'time_dimension = "category"'),
        ('time_dimension = "month"', 'time_dimension = "ghost"'),
        ('from = "fact_sales.customer_id"', 'from = "fact_sales.ghost"'),
        (
            'from = "fact_sales.product_id"',
            'from = "fact_sales.unit_price"',
        ),  # float key to int key
        ('column = "dim_date.year"', 'column = "dim_date.year; DROP"'),
        ('label = "Net Revenue"', 'label = "Net <b>Revenue"'),
        ('label = "Gross Revenue"', 'label = "Net Revenue"'),  # duplicate label
        ('kind = "fact"\ngrain = "order_id"', 'kind = "fact"\ngrain = "ghost"'),
        ('description = "Book catalogue."', 'description = ""'),
        ('format = "percent"\nkind = "ratio"', 'format = "euros"\nkind = "ratio"'),
    ],
)
def test_invalid_models_are_rejected(mutate, old, new):
    with pytest.raises(ModelError):
        load(mutate(old, new))


def test_second_fact_table_is_rejected(mutate):
    with pytest.raises(ModelError):
        load(
            mutate(
                'name = "dim_product"\nkind = "dim"',
                'name = "dim_product"\nkind = "fact"\ngrain = "product_id"',
            )
        )


def test_missing_and_malformed_file(tmp_path):
    with pytest.raises(ModelError):
        load(tmp_path / "missing.toml")
    p = tmp_path / "bad.toml"
    p.write_text("x = [", encoding="utf-8")
    with pytest.raises(ModelError):
        load(p)
