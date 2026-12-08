# Specification - bi-semantic-layer

Status: implemented (v0.1.0). Every requirement below maps to an automated test (45 tests, measured).

## 1. Problem

When a business metric such as "Net Revenue" is written separately in Power BI, in Tableau and in a SQL report,
the three copies drift apart: one forgets to exclude refunds, another counts cancelled orders, a third rounds
differently. Nobody can say which number is right, and trust in all of them erodes.

The goal is to give every metric **one governed definition**, to **generate** the per-tool code from it, and to
**execute** the same definition in a reference implementation that is checked against an independent calculation.

## 2. Scope

In scope:

* A single TOML semantic model: tables, relationships, dimensions and measures, with mandatory descriptions.
* Load-time validation of the model (governance rules).
* Generation of DAX measures, Power Query M, Tableau calculated fields, a data dictionary and an HTML preview.
* A DuckDB reference implementation that executes every measure, optionally grouped by a dimension.
* Verification of the reference implementation against a pure-Python oracle that reads the CSV files directly.
* A deterministic synthetic star schema for a fictional bookstore ("Lumen Books").

Out of scope (deliberate):

* **No `.pbix` or `.twbx` file is produced.**
* **The generated DAX, Power Query M and Tableau fields were NOT executed in Power BI or Tableau.** They are checked
  structurally and by equivalence with the SQL reference, nothing more (see section 9).
* Real data. The repository contains only synthetic rows.
* More than one fact table, many-to-many relationships, row-level security, currency conversion.
* Time intelligence at a grain other than month.
* Publishing to a BI service, scheduling, or reading from a warehouse.

## 3. Model schema (`model/lumen.toml`)

Top level:

| Field | Required | Rule |
|---|---|---|
| `title` | no | free text, defaults to `Semantic model`; HTML-escaped in the dashboard |
| `time_dimension` | yes | must name a declared `[[dimension]]` whose column is of type `date` |

`[[table]]`:

| Field | Required | Rule |
|---|---|---|
| `name` | yes | identifier `^[A-Za-z_][A-Za-z0-9_]*$`, unique |
| `kind` | yes | `fact` or `dim`; exactly one fact table is allowed |
| `description` | yes | non-blank (governance) |
| `grain` | fact only | must name one of the fact table's columns |
| `columns` | yes | non-empty, unique names; each has `name`, `type` (`int`, `float`, `text`, `date`) and an optional `description` |

`[[relationship]]`: `from = "fact.column"`, `to = "dim.column"`. Must go from the fact table to a `dim` table, both
columns must exist and have the same type. The table behind the time dimension must join on a `date` column.

`[[dimension]]`: `name`, `label`, `column = "table.column"`. The table must be reachable by a relationship from the
fact; names are unique; the label matches `^[A-Za-z][A-Za-z0-9 _%-]{0,60}$`.

`[[measure]]`:

| Field | Applies to | Rule |
|---|---|---|
| `name` | all | identifier, unique |
| `label` | all | unique, plain text (`^[A-Za-z][A-Za-z0-9 _%-]{0,60}$`); it becomes the DAX / Tableau name |
| `description` | all | non-blank (governance) |
| `format` | all | `currency` (`#,0.00`), `integer` (`#,0`) or `percent` (`0.0%`) |
| `kind` | all | `sum`, `count_rows`, `distinct_count`, `ratio`, `ytd`, `prior_year`, `yoy_pct` |
| `column` | `sum`, `distinct_count` | column of the fact table; `sum` needs `int` or `float` |
| `filter_column`, `filter_values` | `sum`, `count_rows`, `distinct_count` | optional pair; column of the fact table, non-empty list of short plain strings (`^[A-Za-z0-9_ .-]{1,40}$`) |
| `numerator`, `denominator` | `ratio` | measures defined **earlier** in the file; not time-intelligence measures |
| `base` | `ytd`, `prior_year`, `yoy_pct` | a measure defined **earlier**, of kind `sum` or `count_rows` (additive) |

The shipped model has one fact table (`fact_sales`, grain `order_id`), three dimension tables (`dim_date`,
`dim_product`, `dim_customer`), three relationships, **5 dimensions** and **11 measures**.

Dimensions:

| Name | Column |
|---|---|
| `month` (time dimension) | `dim_date.month_start` |
| `year` | `dim_date.year` |
| `category` | `dim_product.category` |
| `country` | `dim_customer.country` |
| `segment` | `dim_customer.segment` |

Measures:

| Name | Label | Kind | Definition |
|---|---|---|---|
| `net_revenue` | Net Revenue | sum of `revenue` | `status` = paid |
| `gross_revenue` | Gross Revenue | sum of `revenue` | `status` in paid, refunded |
| `refund_amount` | Refund Amount | sum of `revenue` | `status` = refunded |
| `orders` | Orders | count_rows | `status` = paid |
| `customers` | Active Customers | distinct_count of `customer_id` | `status` = paid |
| `units` | Units Sold | sum of `qty` | `status` = paid |
| `aov` | Average Order Value | ratio | `net_revenue` / `orders` |
| `refund_rate` | Refund Rate | ratio | `refund_amount` / `gross_revenue` |
| `net_revenue_ytd` | Net Revenue YTD | ytd | base `net_revenue` |
| `net_revenue_py` | Net Revenue PY | prior_year | base `net_revenue` |
| `net_revenue_yoy` | Net Revenue YoY % | yoy_pct | base `net_revenue` |

## 4. Generated artifacts

`python -m bisl build` writes five files. In the repository, `docs/sample/` holds a reviewed copy of them.

| File | Content |
|---|---|
| `measures.dax` | One block per measure: a `//` description, a `// format:` line and `Label = expression`. Filtered aggregates use `CALCULATE`; ratios use `DIVIDE`; time intelligence uses `TOTALYTD` and `SAMEPERIODLASTYEAR` over the date table key. |
| `power_query.m` | One `let ... in` query per table: reads `<table>.csv` from a `DataFolder` parameter, promotes headers and types every column. A header comment states that it was not executed by the tests. |
| `tableau_fields.txt` | Calculated fields for the 8 non-time-intelligence measures (`IF ... THEN ... END` inside `SUM`, `COUNT`, `COUNTD`). The 3 time-intelligence measures are emitted only as a comment that points to a quick table calculation. |
| `data_dictionary.md` | A measures table (label, kind, format, definition) and, for each table, a column table (name, type, description). |
| `dashboard.html` | Self-contained preview: 7 KPI tiles, an SVG chart of Net Revenue by month against the previous year, and tables by category, country and segment. Numbers come from the DuckDB reference implementation. Contains no script and a restrictive `Content-Security-Policy`. |

The synthetic data (`python -m bisl data`) is a star schema in CSV: `dim_date` (731 days, 2023-01-01 to 2024-12-31),
`dim_product` (40 books), `dim_customer` (300 customers, country and segment only) and `fact_sales` (6,000 order
lines, statuses paid / refunded / cancelled). It has no personal data.

## 5. Functional requirements

| ID | Requirement | Verified by |
|---|---|---|
| FR-1 | The shipped model loads: fact `fact_sales`, time dimension `month`, 11 measures, 5 dimensions, every measure described. | `test_lumen_model_loads` |
| FR-2 | An invalid model is rejected with `ModelError` before anything is generated. 18 mutations of the shipped model are covered: blank description, duplicate name, unknown kind, sum of a text column, unknown filter column, injection-like filter value, forward reference in a ratio, non-additive base for time intelligence, bad time dimension, unknown relationship column, mismatched key types, unsafe dimension column, unsafe or duplicate label, unknown grain, empty table description, unknown format. | `test_invalid_models_are_rejected` (18 cases) |
| FR-3 | A second fact table is rejected. | `test_second_fact_table_is_rejected` |
| FR-4 | A missing or malformed TOML file is a `ModelError`, not a traceback. | `test_missing_and_malformed_file` |
| FR-5 | The reference implementation evaluates every measure, ungrouped or by any dimension; time-intelligence measures only by the time dimension. | `test_totals_match_oracle`, `test_grouped_measures_match_oracle`, `test_time_intelligence_matches_oracle`, `test_errors` |
| FR-6 | Filter values are SQL bound parameters, never inlined; identifiers are quoted and unsafe ones raise. | `test_filter_values_are_bound_not_inlined`, `test_quote_rejects_unsafe_identifiers` |
| FR-7 | Unknown measures or dimensions, injection-like names and a time-intelligence measure by a non-time dimension raise `ModelError`, and the fact table is left intact (6,000 rows). | `test_errors` |
| FR-8 | DAX: one definition per measure, balanced syntax in each block, every `[Measure]` and `table[column]` it mentions exists, filters and functions are the expected ones, string quotes are doubled. | `test_dax_has_every_measure_and_balanced_syntax`, `test_dax_references_resolve`, `test_dax_filters_and_functions` |
| FR-9 | Power Query M: balanced syntax, one typed query per table, every column present with its M type. | `test_power_query_types_every_column` |
| FR-10 | Tableau: balanced syntax, multi-value filters as an `OR` chain, `COUNTD` for distinct counts, no calculated field for time intelligence (3 guidance comments). | `test_tableau_fields` |
| FR-11 | The data dictionary names every measure with its description and every table and column. | `test_dictionary_documents_everything` |
| FR-12 | The dashboard is self-contained (CSP, inline SVG, no external URL, no script) and HTML-escapes model text. | `test_dashboard_is_self_contained_and_escaped`, `test_dashboard_escapes_hostile_title` |
| FR-13 | The CLI runs `check`, `build` and `data`; a failed `check`, a missing data folder or an invalid model returns exit code 2 with `error:` on stderr; `build` writes exactly the five artifacts. | `test_cli`, `test_data_generator_is_deterministic` |

## 6. Quality requirements (measured)

| ID | Requirement | Verified by |
|---|---|---|
| QR-1 | **Equivalence with the oracle.** Totals of all 8 non-time-intelligence measures, the grouped views (category, country, segment, month) and the three time-intelligence measures agree with a pure-Python oracle that reads the CSVs with the `csv` module. Tolerance: relative and absolute `1e-9`. | `test_totals_match_oracle`, `test_grouped_measures_match_oracle` (4 dimensions), `test_time_intelligence_matches_oracle` |
| QR-2 | **Invariants.** Net Revenue sums to the same total across every dimension (additivity); Gross = Net + Refunds; December YTD equals the yearly total. | `test_additivity_across_dimensions`, `test_gross_equals_net_plus_refunds`, `test_december_ytd_equals_yearly_total` |
| QR-3 | **Negative control.** A wrong definition (Net Revenue without the status filter) produces a number different from the reference value, so the comparison is able to fail. | `test_oracle_would_catch_a_wrong_definition` |
| QR-4 | **Determinism.** The same model gives the same DAX text; the same seed gives byte-identical CSV files. | `test_outputs_are_deterministic`, `test_data_generator_is_deterministic` |
| QR-5 | **Model validation.** Governance rules are enforced at load time (FR-2 to FR-4); the invalid-model tests double as negative controls for the validator. | `test_invalid_models_are_rejected`, `test_second_fact_table_is_rejected`, `test_missing_and_malformed_file` |

Measured on this repository: `python -m pytest -q` reports **45 passed** (`test_emit.py` 11, `test_model.py` 21,
`test_reference.py` 13) and `ruff check .` is clean.

## 7. Interfaces

```bash
pip install -e ".[dev]"
python -m bisl data  --out data [--seed 1]
python -m bisl check [--model model/lumen.toml]
python -m bisl build [--model model/lumen.toml] [--data data] [--out build]
```

The `bisl` console script is equivalent to `python -m bisl`.

| Command | Effect | Exit code |
|---|---|---|
| `data` | writes `dim_date.csv`, `dim_product.csv`, `dim_customer.csv`, `fact_sales.csv` (6,000 order lines) | 0 |
| `check` | validates the model and prints the number of tables, dimensions and measures | 0 ok, 2 invalid model |
| `build` | validates, loads the CSVs into DuckDB, writes the five artifacts | 0 ok, 2 invalid model or missing CSV |

Python API: `bisl.model.load(path)` returns a `Model`; `bisl.sqlgen.load_data(model, dir)` returns a DuckDB
connection; `bisl.sqlgen.evaluate(con, model, measure, by=None)` returns `[(dimension_value, value), ...]`;
`bisl.emit.to_dax / to_power_query / to_tableau / to_dictionary(model)` return text; `bisl.dashboard.render(model, con)`
returns HTML.

## 8. Non-functional requirements

* **Runtime:** the full suite runs in a few seconds on a laptop.
* **Reproducibility:** fixed seeds, no network access, no dependence on the clock.
* **Privacy:** no real data; the customer dimension has only country and segment.
* **Portability:** Python 3.10 or newer; runtime dependencies are `duckdb` and, below Python 3.11, `tomli`.
* **CI:** `ruff check` and `pytest` on Python 3.10 and 3.12, then the sample build (`data` and `build`).

## 9. Known limitations

* **No BI tool was used.** There is no `.pbix` or `.twbx`. The DAX, Power Query M and Tableau outputs were never
  executed in Power BI or Tableau. The checks are: balanced brackets, every referenced measure and column exists, and
  the expected function names appear. That catches typos in the generator; it does **not** prove that a BI engine
  accepts the text or returns the same numbers. The numbers are verified only on the **SQL / DuckDB reference
  implementation**, against a Python oracle.
* The generated DAX is structurally checked with regular expressions, not parsed by a DAX parser.
* The oracle is independent of the SQL generator, but it was written by the same author and encodes the same
  reading of each business rule (for example "paid only"). It detects implementation bugs, not a wrong business
  definition.
* Time intelligence is month grain only. In the reference implementation, YTD and prior year are computed over the
  months that appear in the grouped result (months with at least one fact row of any status); a month with no
  fact rows is absent, not zero.
* The negative control (QR-3) compares the reference value with one deliberately wrong number. It shows the
  comparison is sensitive; it does not mutate the model and re-run the whole suite.
* `test_outputs_are_deterministic` checks the DAX output only; the other generators are deterministic by
  construction (plain string building) but are not covered by a dedicated test.
* Tableau time intelligence is not generated: the output only tells the user to use a table calculation.
* One fact table, star schema only; no many-to-many, row-level security or currency conversion.
* `docs/sample/` is a reviewed copy of the generated files. CI rebuilds the outputs but does not compare them with
  `docs/sample/`, so the copy can fall behind the generator.
* Data come from CSV files; the reference implementation is for validation and previews, not a production query
  engine.
