"""The DuckDB reference implementation must agree with an independent pure-Python oracle."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date

import pytest

from bisl.model import ModelError
from bisl.sqlgen import evaluate, expression, q


@pytest.fixture(scope="module")
def oracle(data_dir):
    def rows(name):
        with (data_dir / f"{name}.csv").open(encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    products = {r["product_id"]: r for r in rows("dim_product")}
    customers = {r["customer_id"]: r for r in rows("dim_customer")}
    fact = rows("fact_sales")
    for r in fact:
        r["revenue"], r["qty"] = float(r["revenue"]), int(r["qty"])
        r["category"] = products[r["product_id"]]["category"]
        r["country"] = customers[r["customer_id"]]["country"]
        r["segment"] = customers[r["customer_id"]]["segment"]
        r["month"] = date.fromisoformat(r["order_date"]).replace(day=1)
    return fact


def approx(value):
    return pytest.approx(value, rel=1e-9, abs=1e-9)


def test_totals_match_oracle(model, con, oracle):
    paid = [r for r in oracle if r["status"] == "paid"]
    refunded = [r for r in oracle if r["status"] == "refunded"]
    net = sum(r["revenue"] for r in paid)
    got = lambda name: evaluate(con, model, name)[0][1]
    assert got("net_revenue") == approx(net)
    assert got("refund_amount") == approx(sum(r["revenue"] for r in refunded))
    assert got("gross_revenue") == approx(net + sum(r["revenue"] for r in refunded))
    assert got("orders") == len(paid)
    assert got("customers") == len({r["customer_id"] for r in paid})
    assert got("units") == sum(r["qty"] for r in paid)
    assert got("aov") == approx(net / len(paid))
    assert got("refund_rate") == approx(
        sum(r["revenue"] for r in refunded) / (net + sum(r["revenue"] for r in refunded))
    )


@pytest.mark.parametrize("dim", ["category", "country", "segment", "month"])
def test_grouped_measures_match_oracle(model, con, oracle, dim):
    expected = defaultdict(float)
    orders = defaultdict(int)
    for r in oracle:
        if r["status"] == "paid":
            expected[r[dim]] += r["revenue"]
            orders[r[dim]] += 1
    net = dict(evaluate(con, model, "net_revenue", dim))
    cnt = dict(evaluate(con, model, "orders", dim))
    aov = dict(evaluate(con, model, "aov", dim))
    assert set(net) == set(expected)
    for k in expected:
        assert net[k] == approx(expected[k])
        assert cnt[k] == orders[k]
        assert aov[k] == approx(expected[k] / orders[k])


def test_additivity_across_dimensions(model, con):
    total = evaluate(con, model, "net_revenue")[0][1]
    for dim in ("category", "country", "segment", "month", "year"):
        assert sum(v for _, v in evaluate(con, model, "net_revenue", dim)) == approx(total)


def test_gross_equals_net_plus_refunds(model, con):
    g, n, r = (
        evaluate(con, model, m)[0][1] for m in ("gross_revenue", "net_revenue", "refund_amount")
    )
    assert g == approx(n + r)


def test_time_intelligence_matches_oracle(model, con, oracle):
    monthly = defaultdict(float)
    for r in oracle:
        if r["status"] == "paid":
            monthly[r["month"]] += r["revenue"]
    ytd = dict(evaluate(con, model, "net_revenue_ytd", "month"))
    py = dict(evaluate(con, model, "net_revenue_py", "month"))
    yoy = dict(evaluate(con, model, "net_revenue_yoy", "month"))
    running = defaultdict(float)
    for m in sorted(monthly):
        running[m.year] += monthly[m]
        assert ytd[m] == approx(running[m.year])
        prev = monthly.get(m.replace(year=m.year - 1))
        if prev is None:
            assert py[m] is None and yoy[m] is None  # first year has no comparison
        else:
            assert py[m] == approx(prev)
            assert yoy[m] == approx((monthly[m] - prev) / prev)


def test_december_ytd_equals_yearly_total(model, con):
    by_year = dict(evaluate(con, model, "net_revenue", "year"))
    ytd = dict(evaluate(con, model, "net_revenue_ytd", "month"))
    for year, total in by_year.items():
        assert ytd[date(year, 12, 1)] == approx(total)


def test_oracle_would_catch_a_wrong_definition(model, con, oracle):
    wrong = sum(r["revenue"] for r in oracle)  # ignores the status filter
    assert evaluate(con, model, "net_revenue")[0][1] != approx(wrong)


def test_errors(model, con):
    with pytest.raises(ModelError):
        evaluate(con, model, "nope")
    with pytest.raises(ModelError):
        evaluate(con, model, "net_revenue; DROP TABLE fact_sales")
    with pytest.raises(ModelError):
        evaluate(con, model, "net_revenue", "country; --")
    with pytest.raises(ModelError):
        evaluate(
            con, model, "net_revenue_ytd", "country"
        )  # time intelligence needs the time dimension
    assert con.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0] == 6000


def test_filter_values_are_bound_not_inlined(model):
    params: list = []
    sql = expression(model, model.measures["gross_revenue"], params)
    assert params == ["paid", "refunded"]
    assert "paid" not in sql and sql.count("?") == 2


def test_quote_rejects_unsafe_identifiers():
    assert q("fact_sales") == '"fact_sales"'
    for bad in ('a"b', "a b", "1a", "a;b", ""):
        with pytest.raises(ValueError):
            q(bad)
