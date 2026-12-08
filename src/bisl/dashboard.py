"""Self-contained HTML dashboard preview, computed by the reference implementation."""

from __future__ import annotations

from html import escape as esc

import duckdb

from .model import Model
from .sqlgen import evaluate

_CSS = (
    "body{font:15px/1.5 system-ui,Segoe UI,Arial,sans-serif;margin:0;background:#f5f6f8;color:#1f2937}"
    "header{background:#111827;color:#fff;padding:18px 28px}header h1{margin:0;font-size:21px}"
    "main{max-width:1100px;margin:0 auto;padding:18px}"
    ".kpis{display:flex;gap:12px;flex-wrap:wrap}.kpi{background:#fff;border-radius:8px;padding:12px 18px;"
    "box-shadow:0 1px 3px #0002;min-width:150px}.kpi b{display:block;font-size:23px}"
    ".card{background:#fff;border-radius:8px;padding:6px 18px 14px;margin:14px 0;box-shadow:0 1px 3px #0002;"
    "overflow-x:auto}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px}"
    "table{border-collapse:collapse;width:100%}th,td{padding:5px 8px;border-bottom:1px solid #e5e7eb;text-align:right}"
    "th:first-child,td:first-child{text-align:left}th{font-size:12px;color:#6b7280;text-transform:uppercase}"
    ".muted{color:#6b7280;font-size:13px}"
)


def _fmt(kind: str, value: float | None) -> str:
    if value is None:
        return "n/a"
    return {
        "currency": f"{value:,.0f}",
        "integer": f"{value:,.0f}",
        "percent": f"{100 * value:.1f}%",
    }[kind]


def _fmt_measure(model: Model, name: str, value: float | None) -> str:
    return _fmt(model.measures[name].format, value)


def _chart(months: list[str], cur: list[float | None], py: list[float | None]) -> str:
    w, h, pad = 1000, 260, 30
    top = max([v for v in cur + py if v] or [1])
    step = (w - 2 * pad) / max(len(months), 1)
    y = lambda v: h - pad - (h - 2 * pad) * (v or 0) / top
    bars = "".join(
        f'<rect x="{pad + i * step + 2:.1f}" y="{y(v):.1f}" width="{step - 4:.1f}" height="{h - pad - y(v):.1f}" '
        f'fill="#2563eb"><title>{esc(m)}: {_fmt("currency", v)}</title></rect>'
        for i, (m, v) in enumerate(zip(months, cur))
    )
    pts = " ".join(
        f"{pad + i * step + step / 2:.1f},{y(v):.1f}" for i, v in enumerate(py) if v is not None
    )
    labels = "".join(
        f'<text x="{pad + i * step + step / 2:.1f}" y="{h - 8}" font-size="10" text-anchor="middle" '
        f'fill="#6b7280">{esc(m[2:7])}</text>'
        for i, m in enumerate(months)
        if i % 3 == 0
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" role="img" '
        f'aria-label="Net revenue by month with previous year">{bars}'
        f'<polyline points="{pts}" fill="none" stroke="#f59e0b" stroke-width="2.5"/>{labels}</svg>'
    )


def _table(model: Model, dim: str, measures: list[str], con: duckdb.DuckDBPyConnection) -> str:
    cols = {m: dict(evaluate(con, model, m, dim)) for m in measures}
    keys = sorted(cols[measures[0]], key=lambda k: -(cols[measures[0]][k] or 0))
    head = "".join(f"<th>{esc(model.measures[m].label)}</th>" for m in measures)
    body = "".join(
        f"<tr><td>{esc(str(k))}</td>"
        + "".join(f"<td>{_fmt_measure(model, m, cols[m].get(k))}</td>" for m in measures)
        + "</tr>"
        for k in keys
    )
    return f"<table><thead><tr><th>{esc(model.dimensions[dim].label)}</th>{head}</tr></thead><tbody>{body}</tbody></table>"


def render(model: Model, con: duckdb.DuckDBPyConnection) -> str:
    monthly = {
        n: dict(evaluate(con, model, n, "month"))
        for n in ("net_revenue", "net_revenue_py", "net_revenue_ytd", "net_revenue_yoy")
    }
    months = sorted(monthly["net_revenue"])
    labels = [m.isoformat() for m in months]
    last = months[-1]
    total = {
        n: evaluate(con, model, n)[0][1]
        for n in ("net_revenue", "orders", "aov", "refund_rate", "customers")
    }
    kpis = [(model.measures[n].label, _fmt_measure(model, n, v)) for n, v in total.items()]
    kpis.append(
        (
            f"YTD at {last:%Y-%m}",
            _fmt_measure(model, "net_revenue_ytd", monthly["net_revenue_ytd"][last]),
        )
    )
    kpis.append(
        (
            f"YoY at {last:%Y-%m}",
            _fmt_measure(model, "net_revenue_yoy", monthly["net_revenue_yoy"][last]),
        )
    )
    kpi_html = "".join(f'<div class="kpi"><b>{esc(v)}</b>{esc(k)}</div>' for k, v in kpis)
    chart = _chart(
        labels,
        [monthly["net_revenue"][m] for m in months],
        [monthly["net_revenue_py"][m] for m in months],
    )
    csp = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
    tbl_cols = ["net_revenue", "orders", "aov", "refund_rate"]
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{esc(model.title)}</title><style>{_CSS}</style></head><body>"
        f"<header><h1>{esc(model.title)}</h1><div>Preview computed by the DuckDB reference implementation: "
        "the same measures the DAX and Tableau outputs define.</div></header>"
        f'<main><div class="kpis">{kpi_html}</div>'
        f'<div class="card"><h3>Net Revenue by month <span class="muted">(bars) vs previous year (line)</span></h3>{chart}</div>'
        f'<div class="grid"><div class="card"><h3>By category</h3>{_table(model, "category", tbl_cols, con)}</div>'
        f'<div class="card"><h3>By country</h3>{_table(model, "country", tbl_cols, con)}</div>'
        f'<div class="card"><h3>By segment</h3>{_table(model, "segment", tbl_cols, con)}</div></div>'
        "</main></body></html>"
    )
