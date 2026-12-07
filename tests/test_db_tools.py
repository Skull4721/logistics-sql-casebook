"""Database-backed tooling: the build, constraints, CLI run and perf harness."""

from __future__ import annotations

import psycopg
import pytest

from casebook import cli, db, perf


def test_counts_match_generator(conn, dataset):
    for name, expected in dataset.row_counts().items():
        assert conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0] == expected, name


def test_generated_invoice_amount_column(conn):
    bad = conn.execute(
        "SELECT count(*) FROM invoice_lines WHERE amount <> round(quantity * unit_price, 2)"
    ).fetchone()[0]
    assert bad == 0


def test_identity_sequences_continue_after_copy(conn):
    with conn.transaction(force_rollback=True):
        new_id = conn.execute(
            "INSERT INTO trailers (trailer_number, trailer_type, length_ft) "
            "VALUES ('TEST-1', 'reefer', 53) RETURNING trailer_id"
        ).fetchone()[0]
        assert new_id > conn.execute("SELECT count(*) FROM trailers").fetchone()[0] - 1


@pytest.mark.parametrize(
    "statement",
    [
        # overlapping SCD2 period for the same customer
        "INSERT INTO customer_rate_history (customer_id, rate_per_mile, fuel_surcharge_pct, "
        "valid_from, valid_to) SELECT customer_id, 2, 20, valid_from, NULL "
        "FROM customer_rate_history LIMIT 1",
        # delivered load with no driver
        "UPDATE loads SET driver_id = NULL WHERE load_id = "
        "(SELECT min(load_id) FROM loads WHERE status = 'delivered')",
        # pay period not on a Saturday
        "UPDATE driver_pay SET pay_period_end = pay_period_end - 1 WHERE driver_pay_id = 1",
        # weight above the legal gross limit
        "UPDATE loads SET weight_lbs = 90000 WHERE load_id = 1",
    ],
)
def test_constraints_reject_bad_rows(conn, statement):
    with pytest.raises(psycopg.errors.IntegrityError), conn.transaction(force_rollback=True):
        conn.execute(statement)


def test_run_sql_is_read_only(conn):
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        db.run_sql(conn, "DELETE FROM trailers")


def test_cli_run_formats(conn, test_dsn, capsys):
    assert cli.main(["--dsn", test_dsn, "run", "12", "--format", "csv", "--limit", "2"]) == 0
    out = capsys.readouterr()
    assert out.out.startswith("trainer_id,")
    assert "showing 2 of" in out.err
    assert cli.main(["--dsn", test_dsn, "run", "nope"]) == 2


def test_perf_case_index_drop_is_rolled_back(conn, tmp_path):
    summary = perf.run_case_study(
        conn, runs=1, out_dir=tmp_path, cases=["case1_fk_index_for_lateral"], warmup=0
    )
    assert "| yes |" in summary
    assert (tmp_path / "case1_fk_index_for_lateral_before.txt").read_text().count("Seq Scan on loads")
    still_there = conn.execute(
        "SELECT count(*) FROM pg_indexes WHERE indexname = 'loads_customer_id_idx'"
    ).fetchone()[0]
    assert still_there == 1
    with pytest.raises(ValueError):
        perf.measure(conn, perf.CASES[0], runs=0)


def test_cli_build_small_scale(test_dsn, capsys, dataset, conn):
    """Build at a tiny scale through the CLI, then restore the seed-42 data for other tests."""
    try:
        assert cli.main(["--dsn", test_dsn, "build", "--seed", "3", "--scale", "0.05"]) == 0
        assert "total" in capsys.readouterr().out
    finally:
        db.load_dataset(conn, dataset)
