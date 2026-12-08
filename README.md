# bi-semantic-layer

![ci](https://github.com/Rafapizzas/bi-semantic-layer/actions/workflows/ci.yml/badge.svg)

**Define every business metric once, in one governed file, and generate everything else from it.**
One TOML semantic model produces:

| output | for |
|---|---|
| [`measures.dax`](docs/sample/measures.dax) | Power BI measures (DAX) |
| [`power_query.m`](docs/sample/power_query.m) | Power Query M to load the star schema with the right types |
| [`tableau_fields.txt`](docs/sample/tableau_fields.txt) | Tableau calculated fields |
| [`data_dictionary.md`](docs/sample/data_dictionary.md) | business-readable dictionary |
| [`dashboard.html`](docs/sample/dashboard.html) | preview computed by the reference implementation (download and open locally) |

And a **DuckDB reference implementation** executes the same definitions, so the numbers are *proven*
against an independent pure-Python oracle instead of trusted.

> All data is synthetic ("Lumen Books", a fictional bookstore). Nothing here comes from any employer.

**Documentation:** [Specification](docs/SPECIFICATION.md) · [Design](docs/DESIGN.md).

```mermaid
flowchart LR
    M[model/lumen.toml<br/>tables, relationships,<br/>dimensions, measures] --> V[validate<br/>governance rules]
    V --> D[DAX]
    V --> Q[Power Query M]
    V --> T[Tableau fields]
    V --> K[Data dictionary]
    V --> S[(DuckDB<br/>reference impl.)]
    S --> O{{pure-Python oracle<br/>must agree}}
    S --> H[dashboard.html]
```

## Why it matters

When "Net Revenue" is written separately in Power BI, Tableau and a SQL report, the three drift apart and
nobody trusts any of them. Here a measure has **one** definition, a mandatory business description, and a test
that recomputes it from the raw CSV.

## Quick start

```bash
pip install -e ".[dev]"
python -m bisl data --out data       # synthetic star schema (6,000 order lines, 2023-2024)
python -m bisl check                 # validate model/lumen.toml
python -m bisl build --out build     # DAX, M, Tableau, dictionary, dashboard
```

## The model in 12 lines

```toml
[[measure]]
name = "net_revenue"
label = "Net Revenue"
description = "Revenue of paid orders. Refunded and cancelled orders are excluded."
format = "currency"
kind = "sum"
column = "revenue"
filter_column = "status"
filter_values = ["paid"]
```

becomes

```text
DAX      Net Revenue = CALCULATE ( SUM ( fact_sales[revenue] ), fact_sales[status] = "paid" )
Tableau  SUM(IF [status] = "paid" THEN [revenue] END)
SQL      SUM("fact_sales"."revenue") FILTER (WHERE CAST("fact_sales"."status" AS VARCHAR) IN (?))
```

Measure kinds: `sum`, `count_rows`, `distinct_count` (each with an optional filter), `ratio` of two measures,
and time intelligence on additive measures: `ytd`, `prior_year`, `yoy_pct`.

## Governance rules enforced at load time (all tested)

- every table and measure needs a **description**; labels are unique and plain text;
- exactly one fact table with a declared **grain**; relationships go fact -> dimension with matching types;
- ratios may only reference measures defined **earlier** (no cycles by construction);
- time intelligence only on **additive** measures (a YTD of a distinct count is not a sum of months), and a ratio
  cannot be wrapped in time intelligence; a `sum` must target a numeric column;
- the time table must join on a **date** column (DAX time intelligence requires it);
- identifiers and filter values are validated; SQL identifiers are quoted and values are bound parameters.

## How the numbers are verified (45 tests)

- totals, every grouped view (category, country, segment, month) and the time-intelligence measures are
  compared with a **pure-Python oracle** that reads the CSVs directly;
- invariants: additivity across every dimension, gross = net + refunds, December YTD = yearly total;
- a negative control proves the oracle would catch a wrong definition (net revenue without the status filter);
- the DAX is checked structurally: balanced syntax, every `[Measure]` and `table[column]` it mentions exists.

## Using it in Power BI / Tableau (what you do by hand)

1. Power BI Desktop: create a text parameter `DataFolder`, paste each block of `power_query.m` as a query,
   create the relationships listed in the model, mark `dim_date` as the date table, then add the measures from
   `measures.dax` (or load them with Tabular Editor) and set the format strings shown in the comments.
2. Tableau: connect to the same CSVs, create the calculated fields from `tableau_fields.txt`; for the three
   time-intelligence measures use quick table calculations on the view.

## Honest limits

- **No `.pbix` or `.twbx` is generated**, and the DAX, M and Tableau outputs were **not executed in Power BI or
  Tableau** in this repository: they are validated structurally and by equivalence with the SQL reference.
  Open them in the BI tool and check the totals against `dashboard.html` (they should match).
- One fact table (a star schema), no many-to-many, no row-level security, no currency conversion.
- The reference implementation computes time intelligence at **month grain**. The DAX uses `SAMEPERIODLASTYEAR`
  and `TOTALYTD`, which Power BI evaluates at any grain, but only the month grain is checked here.
- Column descriptions are optional; only tables and measures must have one.
- CI runs the tests and the sample build, but does not diff `docs/sample/` against a fresh build, so regenerate it
  with `python -m bisl build` after changing the model.
- The reference implementation is for validation and previews, not a query engine for production.

## Layout

```text
model/lumen.toml    the semantic model (the only place metrics are defined)
src/bisl/           model.py  sqlgen.py  emit.py  dashboard.py  data.py  cli.py
docs/sample/        generated outputs for reviewers
tests/              45 tests (ruff clean)
```

---

## Resumen en español

**Una sola definición de cada métrica de negocio, en un archivo gobernado; todo lo demás se genera.** Desde un
modelo TOML se producen medidas **DAX** (Power BI), consultas **Power Query M**, campos calculados de
**Tableau**, un diccionario de datos y una vista previa; además, una **implementación de referencia en DuckDB**
ejecuta las mismas definiciones y se contrasta con un cálculo independiente en Python puro (45 pruebas).

Reglas de gobierno: descripción obligatoria en tablas y medidas, un único hecho con grano declarado, razones
sin ciclos, inteligencia de tiempo solo sobre medidas aditivas e identificadores validados.

Límites (honestos): no se genera ningún `.pbix`/`.twbx` y DAX/M/Tableau no se ejecutaron dentro de Power BI ni
Tableau en este repositorio; se validan estructuralmente y por equivalencia con el SQL de referencia. Los datos
son sintéticos (librería ficticia "Lumen Books").
