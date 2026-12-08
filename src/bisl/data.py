"""Deterministic synthetic star schema for the fictional 'Lumen Books' store."""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

COUNTRIES = ["ES", "IE", "PT", "FR", "IT", "NL"]
SEGMENTS = ["consumer", "school", "library"]
CATEGORIES = ["fiction", "history", "science", "children", "cooking"]
START, END = date(2023, 1, 1), date(2024, 12, 31)


def _write(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def generate(out: Path, seed: int = 1, orders: int = 6000) -> None:
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    days = [START + timedelta(days=i) for i in range((END - START).days + 1)]
    _write(
        out / "dim_date.csv", ["date", "year", "quarter", "month_start", "month_name"],
        [[d.isoformat(), d.year, (d.month - 1) // 3 + 1, d.replace(day=1).isoformat(), d.strftime("%B")] for d in days],
    )  # fmt: skip

    products = [
        [p, f"Book {p}", rng.choice(CATEGORIES), round(rng.uniform(6, 45), 2)] for p in range(1, 41)
    ]
    _write(out / "dim_product.csv", ["product_id", "title", "category", "list_price"], products)
    customers = [
        [c, rng.choice(COUNTRIES), rng.choices(SEGMENTS, weights=[70, 20, 10])[0]]
        for c in range(1, 301)
    ]
    _write(out / "dim_customer.csv", ["customer_id", "country", "segment"], customers)

    weights = [
        (1 + i / len(days)) * (1.5 if d.month in (11, 12) else 1.0) for i, d in enumerate(days)
    ]
    rows = []
    for oid, d in enumerate(rng.choices(days, weights=weights, k=orders), start=1):
        prod = rng.choice(products)
        qty = rng.randint(1, 4)
        discount = rng.choice([0.0, 0.0, 0.0, 0.05, 0.1])
        status = rng.choices(["paid", "refunded", "cancelled"], weights=[88, 6, 6])[0]
        rows.append(
            [oid, d.isoformat(), prod[0], rng.randint(1, 300), qty, prod[3], discount,
             round(qty * prod[3] * (1 - discount), 2), status]
        )  # fmt: skip
    rows.sort(key=lambda r: (r[1], r[0]))
    _write(
        out / "fact_sales.csv",
        [
            "order_id",
            "order_date",
            "product_id",
            "customer_id",
            "qty",
            "unit_price",
            "discount",
            "revenue",
            "status",
        ],
        rows,
    )
