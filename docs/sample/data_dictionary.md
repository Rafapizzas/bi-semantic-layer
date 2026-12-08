# Data dictionary: Lumen Books Sales (synthetic)

## Measures

| Measure | Kind | Format | Definition |
|---|---|---|---|
| Net Revenue | sum | #,0.00 | Revenue of paid orders. Refunded and cancelled orders are excluded. |
| Gross Revenue | sum | #,0.00 | Revenue of paid and refunded orders (what was charged before refunds). |
| Refund Amount | sum | #,0.00 | Revenue of refunded orders. |
| Orders | count_rows | #,0 | Number of paid order lines. |
| Active Customers | distinct_count | #,0 | Distinct customers with at least one paid order. |
| Units Sold | sum | #,0 | Units on paid orders. |
| Average Order Value | ratio | #,0.00 | Net Revenue divided by Orders. |
| Refund Rate | ratio | 0.0% | Refund Amount divided by Gross Revenue. |
| Net Revenue YTD | ytd | #,0.00 | Net Revenue accumulated from 1 January to the end of the current month. |
| Net Revenue PY | prior_year | #,0.00 | Net Revenue in the same period of the previous year. |
| Net Revenue YoY % | yoy_pct | 0.0% | Change of Net Revenue versus the same period of the previous year. |

## Tables

### fact_sales (fact)

One row per order line. Statuses: paid, refunded, cancelled.

| Column | Type | Description |
|---|---|---|
| order_id | int | Unique order line id. |
| order_date | date | Day the order was placed. |
| product_id | int | Key to dim_product. |
| customer_id | int | Key to dim_customer. |
| qty | int | Units sold. |
| unit_price | float | List price at the time of sale. |
| discount | float | Discount rate applied (0 to 1). |
| revenue | float | qty x unit_price x (1 - discount). |
| status | text | paid, refunded or cancelled. |

### dim_date (dim)

Calendar, one row per day (2023-01-01 to 2024-12-31).

| Column | Type | Description |
|---|---|---|
| date | date | Calendar day (join key). |
| year | int | Calendar year. |
| quarter | int | Calendar quarter 1-4. |
| month_start | date | First day of the month. |
| month_name | text | English month name. |

### dim_product (dim)

Book catalogue.

| Column | Type | Description |
|---|---|---|
| product_id | int | Product key. |
| title | text | Book title. |
| category | text | Merchandising category. |
| list_price | float | Current list price. |

### dim_customer (dim)

Customers. Contains no personal data: only country and segment.

| Column | Type | Description |
|---|---|---|
| customer_id | int | Customer key. |
| country | text | ISO country code. |
| segment | text | consumer, school or library. |
