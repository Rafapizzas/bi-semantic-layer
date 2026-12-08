"""Command line: ``bisl data``, ``bisl check``, ``bisl build``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import dashboard, emit
from .data import generate
from .model import ModelError, load
from .sqlgen import load_data


def cmd_data(args: argparse.Namespace) -> int:
    generate(Path(args.out), seed=args.seed)
    print(f"synthetic star schema written to {args.out}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    try:
        model = load(args.model)
    except ModelError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        f"ok: {len(model.tables)} tables, {len(model.dimensions)} dimensions, {len(model.measures)} measures"
    )
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    try:
        model = load(args.model)
        con = load_data(model, args.data)
    except (ModelError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "measures.dax": emit.to_dax(model),
        "power_query.m": emit.to_power_query(model),
        "tableau_fields.txt": emit.to_tableau(model),
        "data_dictionary.md": emit.to_dictionary(model),
        "dashboard.html": dashboard.render(model, con),
    }
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8")
    print(f"wrote {', '.join(files)} to {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bisl", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("data", help="write the synthetic star schema CSVs")
    d.add_argument("--out", default="data")
    d.add_argument("--seed", type=int, default=1)
    d.set_defaults(func=cmd_data)
    c = sub.add_parser("check", help="validate the model")
    c.add_argument("--model", default="model/lumen.toml")
    c.set_defaults(func=cmd_check)
    b = sub.add_parser("build", help="generate DAX, M, Tableau fields, dictionary and dashboard")
    b.add_argument("--model", default="model/lumen.toml")
    b.add_argument("--data", default="data")
    b.add_argument("--out", default="build")
    b.set_defaults(func=cmd_build)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
