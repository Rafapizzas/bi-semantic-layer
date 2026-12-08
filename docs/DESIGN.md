# Design - bi-semantic-layer

## 1. Pipeline

```mermaid
flowchart LR
    M[model/lumen.toml<br/>tables, relationships,<br/>dimensions, measures] --> V[model.load<br/>governance validation]
    V --> D[emit: DAX]
    V --> Q[emit: Power Query M]
    V --> T[emit: Tableau fields]
    V --> K[emit: data dictionary]
    V --> S[sqlgen: DuckDB<br/>reference implementation]
    G[data.py<br/>synthetic CSVs] --> S
    G --> O{{test oracle<br/>pure Python on the CSVs}}
    S -. must agree .- O
    S --> H[dashboard: dashboard.html]
```

| Stage | Module | Input -> output |
|---|---|---|
| Load and validate | `model.py` | TOML file -> immutable `Model` (tables, relationships, dimensions, measures) or `ModelError` |
| Emit | `emit.py` | `Model` -> DAX, Power Query M, Tableau fields, data dictionary (plain text) |
| Execute | `sqlgen.py` | `Model` + CSV folder -> DuckDB connection; `evaluate(measure, by)` -> `[(dimension_value, value)]` |
| Preview | `dashboard.py` | `Model` + connection -> self-contained HTML |
| Data | `data.py` | seed -> four CSV files of the synthetic star schema |
| Interface | `cli.py`, `__main__.py` | `data`, `check`, `build` sub-commands |
| Verify | `tests/` | the reference implementation against an independent oracle, plus structural checks of the emitted text |

## 2. Decisions

Each decision lists the alternative that was rejected and why.

| # | Decision | Alternative rejected | Reason |
|---|---|---|---|
| D1 | One TOML model is the single source of truth for every metric | A definition written by hand in each tool | Copies drift. A measure has one definition and one mandatory description; a change is one reviewable diff. TOML needs no code to edit. |
| D2 | Validate the whole model at load time, before any generation | Let each generator discover problems | Governance rules (descriptions, one fact with a grain, unique labels, matching key types, ratios only over earlier measures) apply to every output, so they live in one place and fail early with a clear message. |
| D3 | Generate code from the model with small Python functions | Hand-maintained DAX / M / Tableau files | Generated text cannot disagree with the model. The functions are plain string builders, so they are easy to test and deterministic. |
| D4 | A DuckDB reference implementation executes the same model | Trust the generated DAX without running anything | DAX and Tableau cannot be run here, so the model needs an executable definition. DuckDB is in-process, reads CSV, supports `FILTER` and window functions, and needs no server. |
| D5 | An oracle written in plain Python that reads the CSVs with the `csv` module | Compare the SQL with itself, or snapshot the numbers | A bug in the SQL generator must not be mirrored in the check. The oracle shares no code with `sqlgen.py`. Limit: same author, same reading of the business rules (see risks). |
| D6 | Multi-value filters in Tableau are an `OR` chain: `([status] = "paid" OR [status] = "refunded")` | A set-membership `IN` expression, as in the DAX output | The `OR` form uses only comparison and boolean operators, so the output does not depend on any set syntax. This is a conservative choice made without running Tableau. DAX keeps `IN { ... }`, which is checked by a test for exact text. |
| D7 | Identifiers are validated by regex and quoted; filter values are bound parameters | Interpolating names and values into SQL | A hostile model or filter value cannot change the query. The DAX text escapes quotes by doubling them; the Tableau text relies on the value regex, which excludes quotes. |
| D8 | A ratio may only reference measures defined earlier in the file | A dependency graph with topological sorting | No cycles by construction and no resolution code. The cost is that the file order matters. |
| D9 | Time intelligence only on additive measures (`sum`, `count_rows`) | Allow a YTD of a distinct count | A distinct count is not the sum of its months, so a YTD would be wrong. The model refuses it instead of producing a plausible wrong number. |
| D10 | Tableau time intelligence is not generated; a comment points to a quick table calculation | Generate table-calculation formulas | Those formulas depend on the view layout and could not be checked here. An honest comment is better than unverified code. |
| D11 | Time intelligence at month grain only, mapped to `TOTALYTD` / `SAMEPERIODLASTYEAR` and to a window / self-join in SQL | Day, quarter and year grains | Keeps the DAX and the SQL definitions easy to compare. Other grains would need their own oracle. |
| D12 | The dashboard is static HTML: CSP `default-src 'none'`, inline SVG, no script, all text escaped | A JavaScript charting library | Safe to open from an unknown source, no network, no dependency. A test checks the policy and escaping with a hostile title. |
| D13 | Deterministic synthetic data from a seed | Real or sampled data | No privacy risk, byte-identical files per seed, and the tests do not need a database. |
| D14 | A star schema with one fact table | A general graph of tables | Matches how Power BI and Tableau models are normally built, and keeps join logic to one rule: fact to dimension. |

## 3. How a measure becomes code

```toml
[[measure]]
name = "gross_revenue"
label = "Gross Revenue"
kind = "sum"
column = "revenue"
filter_column = "status"
filter_values = ["paid", "refunded"]
```

| Target | Output |
|---|---|
| DAX | `CALCULATE ( SUM ( fact_sales[revenue] ), fact_sales[status] IN { "paid", "refunded" } )` |
| Tableau | `SUM(IF ([status] = "paid" OR [status] = "refunded") THEN [revenue] END)` |
| SQL (reference) | `SUM("fact_sales"."revenue") FILTER (WHERE CAST("fact_sales"."status" AS VARCHAR) IN (?, ?))` with `["paid", "refunded"]` as parameters |

Ratios become `DIVIDE` in DAX, an `IF den <> 0 THEN num / den END` in Tableau and a division by `NULLIF(den, 0)` in SQL.
In SQL, `ytd` is a running `SUM` partitioned by year, `prior_year` is a self-join on the month minus one year, and
`yoy_pct` is `(current - previous) / NULLIF(previous, 0)`.

## 4. Testing strategy

* **Equivalence with an oracle.** Totals, every grouped view and the time-intelligence measures are recomputed
  from the raw CSVs in plain Python and compared with a tight tolerance (13 tests in `test_reference.py`).
* **Invariants.** Additivity across dimensions, Gross = Net + Refunds, December YTD = yearly total: properties that
  hold whatever the data are.
* **Negative control.** A wrong definition (no status filter) must not equal the reference value.
* **Validator tests.** 18 targeted mutations of the real model must each raise `ModelError`, plus a second fact
  table, a missing file and malformed TOML (21 tests in `test_model.py`).
* **Structural checks of emitted text.** Balanced brackets, every `[Measure]` and `table[column]` resolves, expected
  functions and filters, one typed Power Query per table, dictionary completeness (11 tests in `test_emit.py`).
* **Security checks.** Bound parameters, quoting, injection-like names, a hostile dashboard title.
* **CLI and determinism.** Exit codes, the five output files, seed-stable CSVs.

Total: 45 tests, all passing; `ruff check .` clean. What this strategy cannot show is whether Power BI or Tableau
accepts the generated text and returns the same figures (section 6).

## 5. Path to production

1. **Regenerate and diff in CI.** CI today runs `ruff`, `pytest` and builds the sample outputs. The next step is to
   fail the build when the generated files differ from `docs/sample/` (or from a committed baseline), so the
   copy cannot go stale unnoticed.
2. **Version the model.** Treat `lumen.toml` as an API: semantic versioning, a changelog of definition changes and a
   review rule that a measure change needs a business owner. Labels are the names used in reports, so renaming one
   is a breaking change.
3. **Test in the real tools.** For Power BI, load the generated M and DAX into a dataset and compare the results of
   DAX queries with the reference numbers; for Tableau, export view data and compare. This is the missing half of the
   verification and should block a release.
4. **Warehouse source.** Replace the CSV loader with warehouse tables, and keep DuckDB or the warehouse's own SQL
   dialect as the reference. The oracle would then run on a fixed extract.
5. **Integration with existing semantic layers (conceptual, not implemented).** The same model could be exported
   to, or imported from, dbt's semantic layer, Cube or a similar tool, so that BI tools and SQL consumers share
   one governed definition. The TOML is intentionally small enough to map onto those formats.
6. **Security and governance.** Add row-level security, ownership and certification fields to measures, and a
   data-quality gate before building.

## 6. Risks

| Risk | Impact | Mitigation today | What remains |
|---|---|---|---|
| Generated DAX / M / Tableau never ran in a BI tool | The BI tool may reject the text or give different numbers | Structural tests and equivalence of the SQL reference with the oracle; header comments and README state the limit | Test in real tools (section 5, item 3) |
| The oracle shares the author's reading of each rule | A wrong business definition passes both sides | Descriptions are mandatory and appear in the dictionary for a business reviewer | Business sign-off per measure |
| DAX is checked with regular expressions, not a parser | A syntax error that keeps brackets balanced would pass | Exact-text assertions for filters and functions | A DAX parser or a real engine |
| `docs/sample/` may drift from the generator | Reviewers read stale output | Documented here | Diff step in CI (item 1) |
| Month grain only | Other grains give wrong or unsupported results | Documented; the model rejects time intelligence on non-additive bases | Other grains with their own oracle |
| A month with no fact rows is absent, not zero, in the reference time intelligence | YTD and prior year could differ from DAX on sparse data | Synthetic data covers every month | Calendar-driven SQL (join to `dim_date`) |
| Label is the name used in DAX and Tableau | Renaming breaks downstream reports | Labels are unique and validated | Model versioning (item 2) |
| Reference implementation mistaken for an engine | Misuse for production queries | README and specification say it is for validation and previews | None needed |
