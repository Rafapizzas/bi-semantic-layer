"""Load and validate the semantic model. Everything is checked before any code is generated."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SAFE_VALUE = re.compile(r"^[A-Za-z0-9_ .-]{1,40}$")
SAFE_LABEL = re.compile(r"^[A-Za-z][A-Za-z0-9 _%-]{0,60}$")
TYPES = ("int", "float", "text", "date")
FORMATS = {"currency": "#,0.00", "integer": "#,0", "percent": "0.0%"}
KINDS = ("sum", "count_rows", "distinct_count", "ratio", "ytd", "prior_year", "yoy_pct")
ADDITIVE = ("sum", "count_rows")
TIME_INTEL = ("ytd", "prior_year", "yoy_pct")


class ModelError(ValueError):
    """The semantic model is invalid."""


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    description: str = ""


@dataclass(frozen=True)
class Table:
    name: str
    kind: str  # fact | dim
    description: str
    columns: tuple[Column, ...]
    grain: str | None = None

    def column(self, name: str) -> Column | None:
        return next((c for c in self.columns if c.name == name), None)


@dataclass(frozen=True)
class Relationship:
    from_table: str
    from_column: str
    to_table: str
    to_column: str


@dataclass(frozen=True)
class Dimension:
    name: str
    label: str
    table: str
    column: str


@dataclass(frozen=True)
class Measure:
    name: str
    label: str
    description: str
    format: str
    kind: str
    column: str | None = None
    filter_column: str | None = None
    filter_values: tuple[str, ...] = ()
    numerator: str | None = None
    denominator: str | None = None
    base: str | None = None


@dataclass(frozen=True)
class Model:
    title: str
    fact: str
    time_dimension: str
    tables: dict[str, Table]
    relationships: list[Relationship]
    dimensions: dict[str, Dimension]
    measures: dict[str, Measure] = field(default_factory=dict)

    @property
    def fact_table(self) -> Table:
        return self.tables[self.fact]


def _ident(value: object, where: str) -> str:
    if not isinstance(value, str) or not IDENT.match(value):
        raise ModelError(f"{where}: {value!r} is not a valid identifier")
    return value


def _split(ref: object, where: str) -> tuple[str, str]:
    if not isinstance(ref, str) or ref.count(".") != 1:
        raise ModelError(f"{where}: expected 'table.column', got {ref!r}")
    t, c = ref.split(".")
    return _ident(t, where), _ident(c, where)


def _measure(
    raw: dict, i: int, model_tables: dict[str, Table], fact: str, done: dict[str, Measure]
) -> Measure:
    name = _ident(raw.get("name"), f"measure #{i} name")
    where = f"measure {name}"
    if name in done:
        raise ModelError(f"{where}: duplicate name")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise ModelError(f"{where}: kind must be one of {KINDS}")
    label = raw.get("label", "")
    if not SAFE_LABEL.match(str(label)):
        raise ModelError(f"{where}: label is required (letters, digits, space, _ % -)")
    if any(m.label == label for m in done.values()):
        raise ModelError(f"{where}: duplicate label {label!r}")
    desc = str(raw.get("description", "")).strip()
    if not desc:
        raise ModelError(f"{where}: description is required (governance)")
    fmt = raw.get("format")
    if fmt not in FORMATS:
        raise ModelError(f"{where}: format must be one of {sorted(FORMATS)}")

    fact_t = model_tables[fact]
    col = raw.get("column")
    if kind in ("sum", "count_rows", "distinct_count"):
        if kind != "count_rows":
            c = fact_t.column(_ident(col, f"{where} column"))
            if c is None:
                raise ModelError(f"{where}: column {col!r} not in {fact}")
            if kind == "sum" and c.type not in ("int", "float"):
                raise ModelError(f"{where}: sum needs a numeric column, {col!r} is {c.type}")
        fcol = raw.get("filter_column")
        values = raw.get("filter_values", [])
        if fcol is not None or values:
            if fact_t.column(_ident(fcol, f"{where} filter_column")) is None:
                raise ModelError(f"{where}: filter_column {fcol!r} not in {fact}")
            if not isinstance(values, list) or not values:
                raise ModelError(f"{where}: filter_values must be a non-empty list")
            if not all(isinstance(v, str) and SAFE_VALUE.match(v) for v in values):
                raise ModelError(f"{where}: filter_values must be short plain strings")
        return Measure(
            name, label, desc, fmt, kind,
            column=col if kind != "count_rows" else None,
            filter_column=fcol, filter_values=tuple(values),
        )  # fmt: skip
    if kind == "ratio":
        num, den = raw.get("numerator"), raw.get("denominator")
        for ref in (num, den):
            if ref not in done:
                raise ModelError(f"{where}: {ref!r} must be a measure defined EARLIER in the file")
            if done[ref].kind in TIME_INTEL:
                raise ModelError(f"{where}: ratio of a time-intelligence measure is not supported")
        return Measure(name, label, desc, fmt, kind, numerator=num, denominator=den)
    base = raw.get("base")
    if base not in done:
        raise ModelError(f"{where}: base {base!r} must be a measure defined EARLIER in the file")
    if done[base].kind not in ADDITIVE:
        raise ModelError(f"{where}: time intelligence needs an additive base (sum / count_rows)")
    return Measure(name, label, desc, fmt, kind, base=base)


def load(path: str | Path) -> Model:
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ModelError(f"cannot read {path}: {exc}") from exc

    tables: dict[str, Table] = {}
    for t in raw.get("table", []):
        name = _ident(t.get("name"), "table name")
        if name in tables:
            raise ModelError(f"table {name}: duplicate")
        if t.get("kind") not in ("fact", "dim"):
            raise ModelError(f"table {name}: kind must be 'fact' or 'dim'")
        if not str(t.get("description", "")).strip():
            raise ModelError(f"table {name}: description is required (governance)")
        cols = []
        for c in t.get("columns", []):
            cname = _ident(c.get("name"), f"table {name} column")
            if c.get("type") not in TYPES:
                raise ModelError(f"table {name}.{cname}: type must be one of {TYPES}")
            cols.append(Column(cname, c["type"], str(c.get("description", ""))))
        if not cols or len({c.name for c in cols}) != len(cols):
            raise ModelError(f"table {name}: needs unique columns")
        tables[name] = Table(name, t["kind"], str(t["description"]), tuple(cols), t.get("grain"))

    facts = [t for t in tables.values() if t.kind == "fact"]
    if len(facts) != 1:
        raise ModelError("exactly one fact table is required")
    fact = facts[0].name
    if facts[0].grain is None or facts[0].column(facts[0].grain) is None:
        raise ModelError(f"fact table {fact}: 'grain' must name one of its columns")

    rels: list[Relationship] = []
    for r in raw.get("relationship", []):
        ft, fc = _split(r.get("from"), "relationship.from")
        tt, tc = _split(r.get("to"), "relationship.to")
        if ft != fact or tt not in tables or tables[tt].kind != "dim":
            raise ModelError(f"relationship {ft}.{fc} -> {tt}.{tc}: must go from the fact to a dim")
        if tables[ft].column(fc) is None or tables[tt].column(tc) is None:
            raise ModelError(f"relationship {ft}.{fc} -> {tt}.{tc}: column not found")
        if tables[ft].column(fc).type != tables[tt].column(tc).type:
            raise ModelError(f"relationship {ft}.{fc} -> {tt}.{tc}: column types differ")
        rels.append(Relationship(ft, fc, tt, tc))

    dims: dict[str, Dimension] = {}
    for d in raw.get("dimension", []):
        name = _ident(d.get("name"), "dimension name")
        tname, cname = _split(d.get("column"), f"dimension {name}")
        if tname not in tables or tables[tname].column(cname) is None:
            raise ModelError(f"dimension {name}: {tname}.{cname} not found")
        if not any(r.to_table == tname for r in rels):
            raise ModelError(f"dimension {name}: {tname} has no relationship from the fact")
        if name in dims or not SAFE_LABEL.match(str(d.get("label", ""))):
            raise ModelError(f"dimension {name}: duplicate name or invalid label")
        dims[name] = Dimension(name, d["label"], tname, cname)
    time_dim = raw.get("time_dimension")
    if time_dim not in dims:
        raise ModelError("time_dimension must name a declared dimension")
    time_table = dims[time_dim].table
    if tables[time_table].column(dims[time_dim].column).type != "date":
        raise ModelError("the time dimension must be a date column")
    key = next(r.to_column for r in rels if r.to_table == time_table)
    if tables[time_table].column(key).type != "date":
        raise ModelError(
            f"the time table {time_table} must join on a date column (needed by DAX time intelligence)"
        )

    measures: dict[str, Measure] = {}
    for i, m in enumerate(raw.get("measure", []), start=1):
        meas = _measure(m, i, tables, fact, measures)
        measures[meas.name] = meas
    if not measures:
        raise ModelError("at least one measure is required")
    return Model(
        str(raw.get("title", "Semantic model")), fact, time_dim, tables, rels, dims, measures
    )
