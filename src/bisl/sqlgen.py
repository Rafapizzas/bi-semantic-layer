"""DuckDB reference implementation of the model: the executable definition of every measure.

Identifiers come from the validated model and are quoted; filter values are bound parameters.
"""

from __future__ import annotations

import duckdb

from .model import ADDITIVE, IDENT, TIME_INTEL, Measure, Model, ModelError


def q(name: str) -> str:
    if not IDENT.match(name):
        raise ValueError(f"unsafe identifier {name!r}")
    return f'"{name}"'


def _agg(model: Model, m: Measure, params: list) -> str:
    fact = q(model.fact)
    if m.kind == "sum":
        sql = f"SUM({fact}.{q(m.column)})"
    elif m.kind == "count_rows":
        sql = "COUNT(*)"
    elif m.kind == "distinct_count":
        sql = f"COUNT(DISTINCT {fact}.{q(m.column)})"
    else:
        raise AssertionError(m.kind)
    if m.filter_column:
        marks = ", ".join("?" for _ in m.filter_values)
        sql += f" FILTER (WHERE CAST({fact}.{q(m.filter_column)} AS VARCHAR) IN ({marks}))"
        params.extend(m.filter_values)
    return sql


def expression(model: Model, m: Measure, params: list) -> str:
    """SQL expression of a non-time-intelligence measure; ``params`` receives bound values in order."""
    if m.kind == "ratio":
        num = expression(model, model.measures[m.numerator], params)
        den = expression(model, model.measures[m.denominator], params)
        return f"CAST({num} AS DOUBLE) / NULLIF(CAST({den} AS DOUBLE), 0)"
    return _agg(model, m, params)


def _from(model: Model, dim_names: list[str]) -> str:
    fact = q(model.fact)
    joined: set[str] = set()
    sql = f"FROM {fact}"
    for d in dim_names:
        table = model.dimensions[d].table
        if table in joined:
            continue
        joined.add(table)
        rel = next(r for r in model.relationships if r.to_table == table)
        sql += (
            f" LEFT JOIN {q(table)} ON {fact}.{q(rel.from_column)} = {q(table)}.{q(rel.to_column)}"
        )
    return sql


def _grouped(model: Model, m: Measure, by: str | None) -> tuple[str, list]:
    params: list = []
    expr = expression(model, m, params)
    if by is None:
        return f"SELECT NULL AS dim, {expr} AS value {_from(model, [])}", params
    d = model.dimensions[by]
    col = f"{q(d.table)}.{q(d.column)}"
    return (
        f"SELECT {col} AS dim, {expr} AS value {_from(model, [by])} GROUP BY 1 ORDER BY 1",
        params,
    )


def evaluate(
    con: duckdb.DuckDBPyConnection, model: Model, name: str, by: str | None = None
) -> list[tuple]:
    """Return ``[(dimension_value, measure_value), ...]``. Time-intelligence measures need ``by`` = the time dimension."""
    if name not in model.measures:
        raise ModelError(f"unknown measure {name!r}")
    if by is not None and by not in model.dimensions:
        raise ModelError(f"unknown dimension {by!r}")
    m = model.measures[name]
    if m.kind not in TIME_INTEL:
        sql, params = _grouped(model, m, by)
        return con.execute(sql, params).fetchall()

    if by != model.time_dimension:
        raise ModelError(f"{name} is time intelligence: evaluate it by {model.time_dimension!r}")
    base = model.measures[m.base]
    assert base.kind in ADDITIVE
    inner, params = _grouped(model, base, by)
    cte = f"WITH m AS ({inner})"
    if m.kind == "ytd":
        sql = f"{cte} SELECT dim, SUM(value) OVER (PARTITION BY EXTRACT(year FROM dim) ORDER BY dim) FROM m ORDER BY 1"
    elif m.kind == "prior_year":
        sql = f"{cte} SELECT a.dim, b.value FROM m a LEFT JOIN m b ON b.dim = a.dim - INTERVAL 1 YEAR ORDER BY 1"
    else:
        sql = (
            f"{cte} SELECT a.dim, (a.value - b.value) / NULLIF(b.value, 0) "
            "FROM m a LEFT JOIN m b ON b.dim = a.dim - INTERVAL 1 YEAR ORDER BY 1"
        )
    return con.execute(sql, params).fetchall()


def load_data(model: Model, data_dir: str) -> duckdb.DuckDBPyConnection:
    """Load the model's tables from ``<data_dir>/<table>.csv`` with the declared column types."""
    from pathlib import Path

    duck = {"int": "BIGINT", "float": "DOUBLE", "text": "VARCHAR", "date": "DATE"}
    con = duckdb.connect(":memory:")
    for t in model.tables.values():
        path = Path(data_dir) / f"{t.name}.csv"
        if not path.is_file():
            raise FileNotFoundError(f"missing data file: {path}")
        types = ", ".join(f"'{c.name}': '{duck[c.type]}'" for c in t.columns)
        con.execute(
            f"CREATE TABLE {q(t.name)} AS SELECT * FROM read_csv(?, header=true, columns={{{types}}})",
            [path.as_posix()],
        )
    return con
