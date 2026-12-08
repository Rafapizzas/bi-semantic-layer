from __future__ import annotations

import re

from bisl import cli, dashboard, emit
from bisl.model import load
from bisl.sqlgen import load_data

from .conftest import MODEL_PATH


def _balanced(text: str) -> bool:
    return all(text.count(a) == text.count(b) for a, b in ("()", "[]", "{}"))


def test_dax_has_every_measure_and_balanced_syntax(model):
    dax = emit.to_dax(model)
    for m in model.measures.values():
        block = dax.split(f"\n{m.label} =\n", 1)[1].split("\n\n", 1)[0]
        assert _balanced(block), m.name
    assert dax.count(" =\n") == len(model.measures)


def test_dax_references_resolve(model):
    labels = {m.label for m in model.measures.values()}
    columns = {f"{t.name}[{c.name}]" for t in model.tables.values() for c in t.columns}
    dax = emit.to_dax(model)
    code = "\n".join(line for line in dax.splitlines() if not line.startswith("//"))
    for ident, inner in re.findall(r"([A-Za-z_]*)\[([^\]]+)\]", code):
        if ident:
            assert f"{ident}[{inner}]" in columns, f"unknown column {ident}[{inner}]"
        else:
            assert inner in labels, f"unknown measure [{inner}]"


def test_dax_filters_and_functions(model):
    dax = emit.to_dax(model)
    assert 'fact_sales[status] IN { "paid", "refunded" }' in dax
    assert "TOTALYTD ( [Net Revenue], dim_date[date] )" in dax
    assert "SAMEPERIODLASTYEAR ( dim_date[date] )" in dax
    assert "DIVIDE ( [Net Revenue], [Orders] )" in dax
    assert emit._dax_str('a"b') == '"a""b"'


def test_tableau_fields(model):
    tab = emit.to_tableau(model)
    code = "\n".join(line for line in tab.splitlines() if not line.startswith("//"))
    assert _balanced(code)
    assert 'COUNTD(IF [status] = "paid" THEN [customer_id] END)' in tab
    assert '([status] = "paid" OR [status] = "refunded")' in tab
    assert "Net Revenue YTD:\n" not in tab  # time intelligence is a table calc, not a field
    assert tab.count("time intelligence") == 3


def test_power_query_types_every_column(model):
    m = emit.to_power_query(model)
    assert _balanced(m)
    assert m.count("Table.TransformColumnTypes") == len(model.tables)
    for t in model.tables.values():
        assert f'"{t.name}.csv"' in m
        for c in t.columns:
            assert f'{{"{c.name}", {emit.M_TYPES[c.type]}}}' in m


def test_dictionary_documents_everything(model):
    md = emit.to_dictionary(model)
    for m in model.measures.values():
        assert m.label in md and m.description in md
    for t in model.tables.values():
        assert t.name in md and all(c.name in md for c in t.columns)


def test_outputs_are_deterministic(model):
    assert emit.to_dax(model) == emit.to_dax(load(MODEL_PATH))


def test_dashboard_is_self_contained_and_escaped(model, con):
    html = dashboard.render(model, con)
    assert "default-src 'none'" in html and "<svg" in html and "Net Revenue" in html
    assert not re.search(r'(src|href)\s*=\s*["\']?https?://', html)
    assert "<script" not in html


def test_dashboard_escapes_hostile_title(mutate, data_dir):
    path = mutate('title = "Lumen Books Sales (synthetic)"', 'title = "<script>alert(1)</script>"')
    model = load(path)
    html = dashboard.render(model, load_data(model, str(data_dir)))
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


def test_cli(tmp_path, data_dir, capsys):
    out = tmp_path / "build"
    assert cli.main(["check", "--model", str(MODEL_PATH)]) == 0
    assert (
        cli.main(["build", "--model", str(MODEL_PATH), "--data", str(data_dir), "--out", str(out)])
        == 0
    )
    assert sorted(p.name for p in out.iterdir()) == [
        "dashboard.html", "data_dictionary.md", "measures.dax", "power_query.m", "tableau_fields.txt",
    ]  # fmt: skip
    assert (
        cli.main(
            [
                "build",
                "--model",
                str(MODEL_PATH),
                "--data",
                str(tmp_path / "none"),
                "--out",
                str(out),
            ]
        )
        == 2
    )
    bad = tmp_path / "bad.toml"
    bad.write_text("x = 1", encoding="utf-8")
    assert cli.main(["check", "--model", str(bad)]) == 2
    assert "error:" in capsys.readouterr().err


def test_data_generator_is_deterministic(tmp_path):
    cli.main(["data", "--out", str(tmp_path / "a"), "--seed", "5"])
    cli.main(["data", "--out", str(tmp_path / "b"), "--seed", "5"])
    for f in (tmp_path / "a").glob("*.csv"):
        assert f.read_bytes() == (tmp_path / "b" / f.name).read_bytes()
    assert (tmp_path / "a" / "fact_sales.csv").exists()
