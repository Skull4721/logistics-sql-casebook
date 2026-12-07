"""Command line: build the database, list and run the casebook queries.

python -m casebook build [--seed 42] [--scale 1.0]
python -m casebook list
python -m casebook run 18 [--format text|markdown|csv] [--limit 20]
python -m casebook catalog            # README table
python -m casebook perf               # performance case study (EXPLAIN ANALYZE)
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from casebook import catalog
from casebook.formatting import FORMATTERS


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="casebook", description=__doc__.split("\n")[0])
    p.add_argument("--dsn", help="Postgres URL (default: $DATABASE_URL)")
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="generate data and (re)build the logistics schema")
    b.add_argument("--seed", type=int, default=42)
    b.add_argument("--scale", type=float, default=1.0)

    sub.add_parser("list", help="list the query files")

    r = sub.add_parser("run", help="run one query by number or name")
    r.add_argument("query")
    r.add_argument("--format", choices=sorted(FORMATTERS), default="text")
    r.add_argument("--limit", type=int, default=50, help="rows to print (0 = all)")

    sub.add_parser("catalog", help="print the README question/skills/file table")

    pf = sub.add_parser("perf", help="run the performance case study")
    pf.add_argument("--runs", type=int, default=3, help="timed runs per variant")
    pf.add_argument("--out", default="docs/performance", help="folder for the plans")
    pf.add_argument("--case", action="append", dest="cases", help="only this case key (repeatable)")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    if args.command == "list":
        for q in catalog.load_queries():
            print(f"{q.number}  {q.slug:<42} {q.header.get('Question', '')}")
        return 0

    if args.command == "catalog":
        print(catalog.catalog_markdown(catalog.load_queries()))
        return 0

    # commands below need a database; import lazily so `list` works without a driver
    from casebook import db

    if args.command == "build":
        from casebook.generator import GeneratorConfig

        report = db.build(args.dsn, GeneratorConfig(seed=args.seed, scale=args.scale))
        width = max(len(n) for n in report.row_counts)
        for name, count in report.row_counts.items():
            print(f"{name:<{width}}  {count:>8,}")
        print(f"{'total':<{width}}  {report.total_rows:>8,}")
        print(f"generated in {report.generate_seconds}s, loaded in {report.load_seconds}s")
        return 0

    if args.command == "run":
        try:
            query = catalog.find_query(catalog.load_queries(), args.query)
        except KeyError as exc:
            print(exc.args[0], file=sys.stderr)
            return 2
        with db.connect(args.dsn) as conn:
            columns, rows = db.run_sql(conn, query.sql)
        shown = rows if args.limit == 0 else rows[: args.limit]
        print(f"-- {query.name}: {query.header.get('Question', '')}", file=sys.stderr)
        print(FORMATTERS[args.format](columns, shown))
        if len(shown) < len(rows):
            print(f"-- showing {len(shown)} of {len(rows)} rows", file=sys.stderr)
        return 0

    if args.command == "perf":
        from casebook import perf

        with db.connect(args.dsn) as conn:
            print(perf.run_case_study(conn, runs=args.runs, out_dir=args.out, cases=args.cases))
        return 0

    return 1  # pragma: no cover - argparse enforces the choices


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
