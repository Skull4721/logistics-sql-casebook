"""Catalog parsing, formatting, CLI and the performance harness."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from casebook import catalog, cli, perf
from casebook.formatting import cell, to_csv, to_markdown, to_text

# ----------------------------------------------------------------- catalog


def test_every_query_file_has_a_complete_header():
    queries = catalog.load_queries()
    assert len(queries) >= 30
    for q in queries:
        assert catalog.missing_keys(q.header) == [], q.name
        assert q.section, q.name
        assert q.skills, q.name


def test_parse_header_continuation_and_stop():
    sql = "-- Question: first\n--   second\n-- Skills: a, b\nSELECT 1;\n-- Ignored: x"
    header = catalog.parse_header(sql)
    assert header == {"Question": "first second", "Skills": "a, b"}
    assert catalog.missing_keys(header) == ["Why it matters", "Technique", "Assumptions"]


def test_find_query_by_number_name_and_slug():
    queries = catalog.load_queries()
    assert catalog.find_query(queries, "7").number == "07"
    assert catalog.find_query(queries, "07_deadhead_by_driver.sql").slug == "deadhead_by_driver"
    assert catalog.find_query(queries, "deadhead_by_driver").number == "07"
    with pytest.raises(KeyError):
        catalog.find_query(queries, "99")


def test_load_queries_rejects_bad_names(tmp_path: Path):
    (tmp_path / "bad name.sql").write_text("SELECT 1")
    with pytest.raises(ValueError):
        catalog.load_queries(tmp_path)


def test_load_queries_rejects_duplicate_numbers(tmp_path: Path):
    (tmp_path / "01_a.sql").write_text("SELECT 1")
    (tmp_path / "01_b.sql").write_text("SELECT 1")
    with pytest.raises(ValueError):
        catalog.load_queries(tmp_path)


def test_catalog_markdown_links_every_file():
    queries = catalog.load_queries()
    md = catalog.catalog_markdown(queries)
    for q in queries:
        assert f"(sql/queries/{q.path.name})" in md
    assert md.count("\n") == len(queries) + 1


# ----------------------------------------------------------------- formatting


def test_cell_rendering():
    assert cell(None) == ""
    assert cell(True) == "true"
    assert cell(1.50) == "1.5"
    assert cell(Decimal("12.00")) == "12"
    assert cell(Decimal("12.50")) == "12.50"
    assert cell(datetime(2025, 1, 2, 3, 4, 5)) == "2025-01-02 03:04"
    assert cell(date(2025, 1, 2)) == "2025-01-02"
    assert cell([1, 2]) == "[1, 2]"


def test_formatters():
    cols, data = ["a", "b"], [(1, "x|y"), (None, "z")]
    text = to_text(cols, data)
    assert text.splitlines()[0].startswith("a")
    assert len(text.splitlines()) == 4
    md = to_markdown(cols, data)
    assert "x\\|y" in md and md.splitlines()[1] == "|---|---|"
    assert to_csv(cols, data) == "a,b\n1,x|y\n,z\n"


# ----------------------------------------------------------------- cli (no database)


def test_cli_list_and_catalog(capsys):
    assert cli.main(["list"]) == 0
    assert "deadhead_by_driver" in capsys.readouterr().out
    assert cli.main(["catalog"]) == 0
    assert "| # | Question |" in capsys.readouterr().out


# ----------------------------------------------------------------- perf (pure parts)


def test_strip_sql_and_parse_execution():
    assert perf.strip_sql("-- c\nSELECT 1;\n  -- d\n") == "SELECT 1"
    assert perf.parse_execution_ms("x\nExecution Time: 12.345 ms") == 12.345
    with pytest.raises(ValueError):
        perf.parse_execution_ms("Planning Time: 1 ms")


def test_cases_point_at_existing_files():
    for case in perf.CASES:
        assert case.before_sql() and case.after_sql()


def test_summary_markdown():
    m = perf.Measurement(perf.CASES[0], [10.0, 12.0, 11.0], [1.0, 2.0, 1.0], "", "", True)
    assert m.before_median == 11.0 and m.after_median == 1.0 and m.speedup == 11.0
    md = perf.summary_markdown([m], "PostgreSQL 16")
    assert "11.0x" in md and "| yes |" in md
    zero = perf.Measurement(perf.CASES[0], [1.0], [0.0], "", "", False)
    assert zero.speedup == float("inf")
