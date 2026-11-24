#!/usr/bin/env python3
"""
fill_log.py — ARIA Bull Put Spread Live Fill Log
------------------------------------------------
Records leg quotes, limit prices, and actual fills for live spread execution tracking.
Uses Python 3 standard library only. Thread/process-safe via fcntl and atomic replace.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import fcntl
import io
import os
from pathlib import Path
import re
import sys
import tempfile

COLUMNS = [
    "id",
    "created_at_utc",
    "source",
    "ticker",
    "expiry",
    "short_strike",
    "long_strike",
    "contracts",
    "short_bid",
    "short_ask",
    "long_bid",
    "long_ask",
    "mid_credit",
    "natural_credit",
    "suggested_limit",
    "initial_limit",
    "final_limit",
    "fill_credit",
    "fill_recorded_at_utc",
    "notes",
]


def get_default_path() -> Path:
    aria_home = os.environ.get("ARIA_HOME")
    if aria_home:
        base = Path(aria_home)
    else:
        base = Path(__file__).resolve().parent.parent
    return base / "state" / "fills" / "fill_log.csv"


def format_calc(val: float | None) -> str:
    if val is None:
        return ""
    r = round(val, 4)
    s2 = f"{r:.2f}"
    if abs(float(s2) - r) < 1e-6:
        return s2
    return f"{r:.4f}".rstrip("0").rstrip(".")


def validate_ticker(ticker: str) -> str:
    if not isinstance(ticker, str) or not re.match(r"^[A-Z]{1,6}$", ticker):
        sys.stderr.write(f"Validation error: ticker must be 1 to 6 uppercase letters, got {ticker!r}\n")
        sys.exit(2)
    return ticker


def validate_expiry(expiry: str) -> str:
    if not isinstance(expiry, str) or len(expiry) != 10:
        sys.stderr.write(f"Validation error: expiry must be a valid date in YYYY-MM-DD format, got {expiry!r}\n")
        sys.exit(2)
    try:
        dt = datetime.strptime(expiry, "%Y-%m-%d")
        if dt.strftime("%Y-%m-%d") != expiry:
            raise ValueError
    except Exception:
        sys.stderr.write(f"Validation error: expiry must be a valid date in YYYY-MM-DD format, got {expiry!r}\n")
        sys.exit(2)
    return expiry


def validate_price(val, name: str) -> float:
    try:
        f = float(val)
        if f < 0 or f != f or f == float("inf") or f == float("-inf"):
            raise ValueError
        return f
    except Exception:
        sys.stderr.write(f"Validation error: {name} must be a number >= 0, got {val!r}\n")
        sys.exit(2)


def validate_optional_price(val, name: str) -> float | None:
    if val is None or val == "":
        return None
    return validate_price(val, name)


def validate_strikes(short_val, long_val) -> tuple[float, float]:
    short_strike = validate_price(short_val, "short strike")
    long_strike = validate_price(long_val, "long strike")
    if short_strike <= long_strike:
        sys.stderr.write(f"Validation error: short strike ({short_strike}) must be greater than long strike ({long_strike})\n")
        sys.exit(2)
    return short_strike, long_strike


def validate_bid_ask(bid: float, ask: float, prefix: str):
    if bid > ask:
        sys.stderr.write(f"Validation error: {prefix}_bid ({bid}) must be <= {prefix}_ask ({ask})\n")
        sys.exit(2)


def validate_optional_contracts(val) -> int | None:
    if val is None or val == "":
        return None
    try:
        n = int(val)
        if n < 0:
            raise ValueError
        return n
    except Exception:
        sys.stderr.write(f"Validation error: contracts must be an integer >= 0, got {val!r}\n")
        sys.exit(2)


def row_matches(row: dict, ticker: str, expiry: str, short_strike: float, long_strike: float) -> bool:
    if row.get("ticker", "").strip().upper() != ticker.strip().upper():
        return False
    if row.get("expiry", "").strip() != expiry.strip():
        return False
    try:
        r_short = float(row.get("short_strike", ""))
        r_long = float(row.get("long_strike", ""))
        return abs(r_short - short_strike) < 1e-5 and abs(r_long - long_strike) < 1e-5
    except (ValueError, TypeError):
        return False


def next_id(rows: list[dict]) -> str:
    max_id = 0
    for r in rows:
        val = r.get("id", "")
        if str(val).isdigit():
            max_id = max(max_id, int(val))
    return str(max_id + 1)


def atomic_update(path: Path, update_fn):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with open(lock_path, "w") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            rows = []
            if path.exists():
                with open(path, "r", newline="", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    rows = list(reader)

            result, new_rows = update_fn(rows)

            if new_rows is not None:
                tmp = tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, newline="", encoding="utf-8")
                try:
                    writer = csv.DictWriter(tmp, fieldnames=COLUMNS)
                    writer.writeheader()
                    writer.writerows(new_rows)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    tmp.close()
                    os.replace(tmp.name, path)
                except Exception:
                    if os.path.exists(tmp.name):
                        os.remove(tmp.name)
                    raise
            return result
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def handle_snapshot(path: Path, args) -> int:
    ticker = validate_ticker(args.ticker)
    expiry = validate_expiry(args.expiry)
    short_strike, long_strike = validate_strikes(args.short, args.long)
    short_bid = validate_price(args.short_bid, "short bid")
    short_ask = validate_price(args.short_ask, "short ask")
    validate_bid_ask(short_bid, short_ask, "short")
    long_bid = validate_price(args.long_bid, "long bid")
    long_ask = validate_price(args.long_ask, "long ask")
    validate_bid_ask(long_bid, long_ask, "long")
    suggested_limit = validate_optional_price(args.suggested_limit, "suggested limit")
    contracts = validate_optional_contracts(args.contracts)

    mid_credit = (short_bid + short_ask) / 2.0 - (long_bid + long_ask) / 2.0
    natural_credit = short_bid - long_ask

    def updater(rows):
        new_id = next_id(rows)
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        new_row = {col: "" for col in COLUMNS}
        new_row["id"] = new_id
        new_row["created_at_utc"] = now_utc
        new_row["source"] = args.source or "scan"
        new_row["ticker"] = ticker
        new_row["expiry"] = expiry
        new_row["short_strike"] = str(args.short)
        new_row["long_strike"] = str(args.long)
        if contracts is not None:
            new_row["contracts"] = str(contracts)
        new_row["short_bid"] = format_calc(short_bid)
        new_row["short_ask"] = format_calc(short_ask)
        new_row["long_bid"] = format_calc(long_bid)
        new_row["long_ask"] = format_calc(long_ask)
        new_row["mid_credit"] = format_calc(mid_credit)
        new_row["natural_credit"] = format_calc(natural_credit)
        if suggested_limit is not None:
            new_row["suggested_limit"] = format_calc(suggested_limit)
        if getattr(args, "notes", None):
            new_row["notes"] = args.notes
        rows.append(new_row)
        return new_id, rows

    res_id = atomic_update(path, updater)
    print(res_id)
    return 0


def handle_limits(path: Path, args) -> int:
    ticker = validate_ticker(args.ticker)
    expiry = validate_expiry(args.expiry)
    short_strike, long_strike = validate_strikes(args.short, args.long)
    initial_limit = validate_price(args.initial, "initial limit")
    final_limit = validate_optional_price(args.final, "final limit")

    def updater(rows):
        matching_indices = [
            i for i, r in enumerate(rows)
            if row_matches(r, ticker, expiry, short_strike, long_strike)
        ]
        if matching_indices:
            idx = matching_indices[-1]
            rows[idx]["initial_limit"] = format_calc(initial_limit)
            if final_limit is not None:
                rows[idx]["final_limit"] = format_calc(final_limit)
            if getattr(args, "notes", None):
                rows[idx]["notes"] = args.notes
            return rows[idx]["id"], rows
        else:
            new_id = next_id(rows)
            now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            new_row = {col: "" for col in COLUMNS}
            new_row["id"] = new_id
            new_row["created_at_utc"] = now_utc
            new_row["source"] = "manual"
            new_row["ticker"] = ticker
            new_row["expiry"] = expiry
            new_row["short_strike"] = str(args.short)
            new_row["long_strike"] = str(args.long)
            new_row["initial_limit"] = format_calc(initial_limit)
            if final_limit is not None:
                new_row["final_limit"] = format_calc(final_limit)
            if getattr(args, "notes", None):
                new_row["notes"] = args.notes
            rows.append(new_row)
            return new_id, rows

    res_id = atomic_update(path, updater)
    print(res_id)
    return 0


def handle_fill(path: Path, args) -> int:
    ticker = validate_ticker(args.ticker)
    expiry = validate_expiry(args.expiry)
    short_strike, long_strike = validate_strikes(args.short, args.long)
    fill_credit = validate_price(args.fill_credit, "fill credit")
    contracts = validate_optional_contracts(args.contracts)

    def updater(rows):
        matching_indices = [
            i for i, r in enumerate(rows)
            if row_matches(r, ticker, expiry, short_strike, long_strike)
        ]
        if matching_indices:
            empty_fill_indices = [
                i for i in matching_indices
                if not rows[i].get("fill_credit", "").strip()
            ]
            if empty_fill_indices:
                idx = empty_fill_indices[-1]
                now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                rows[idx]["fill_credit"] = format_calc(fill_credit)
                rows[idx]["fill_recorded_at_utc"] = now_utc
                if contracts is not None:
                    rows[idx]["contracts"] = str(contracts)
                if getattr(args, "notes", None):
                    rows[idx]["notes"] = args.notes
                return ("recorded", rows[idx]["id"]), rows
            else:
                return ("already recorded", None), None
        else:
            new_id = next_id(rows)
            now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            new_row = {col: "" for col in COLUMNS}
            new_row["id"] = new_id
            new_row["created_at_utc"] = now_utc
            new_row["source"] = "exit-guard"
            new_row["ticker"] = ticker
            new_row["expiry"] = expiry
            new_row["short_strike"] = str(args.short)
            new_row["long_strike"] = str(args.long)
            if contracts is not None:
                new_row["contracts"] = str(contracts)
            new_row["fill_credit"] = format_calc(fill_credit)
            new_row["fill_recorded_at_utc"] = now_utc
            if getattr(args, "notes", None):
                new_row["notes"] = args.notes
            rows.append(new_row)
            return ("new", new_id), rows

    status, row_id = atomic_update(path, updater)
    if status == "already recorded":
        print("already recorded")
        return 0
    else:
        print(row_id)
        return 0


def handle_show(path: Path) -> int:
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            sys.stdout.write(f.read())
    else:
        print(",".join(COLUMNS))
    return 0


def run_self_tests() -> int:
    print("Running fill_log.py self-test...")
    with tempfile.TemporaryDirectory() as tmpdir:
        test_csv = Path(tmpdir) / "test_fills.csv"

        # 1. Snapshot math test
        args_snap = argparse.Namespace(
            ticker="AAPL",
            expiry="2026-12-18",
            short="150",
            long="145",
            short_bid="2.50",
            short_ask="2.60",
            long_bid="1.00",
            long_ask="1.10",
            suggested_limit="1.50",
            source="scan",
            contracts="3",
            notes="snapshot test",
        )
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            rc = handle_snapshot(test_csv, args_snap)
            out_snap = sys.stdout.getvalue().strip()
        finally:
            sys.stdout = old_stdout

        assert rc == 0, f"snapshot failed with rc={rc}"
        assert out_snap == "1", f"expected id 1, got {out_snap}"

        with open(test_csv, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 1
        r0 = rows[0]
        assert r0["id"] == "1"
        assert r0["ticker"] == "AAPL"
        assert r0["expiry"] == "2026-12-18"
        assert r0["short_strike"] == "150"
        assert r0["long_strike"] == "145"
        # mid_credit = (2.50+2.60)/2 - (1.00+1.10)/2 = 2.55 - 1.05 = 1.50
        assert r0["mid_credit"] == "1.50", f"mid_credit={r0['mid_credit']}"
        # natural_credit = 2.50 - 1.10 = 1.40
        assert r0["natural_credit"] == "1.40", f"natural_credit={r0['natural_credit']}"
        assert r0["suggested_limit"] == "1.50"
        assert r0["source"] == "scan"
        print("  [PASS] snapshot math")

        # 2. Limits on match
        args_lim_match = argparse.Namespace(
            ticker="AAPL",
            expiry="2026-12-18",
            short="150",
            long="145",
            initial="1.55",
            final="1.50",
            notes="updated limit",
        )
        sys.stdout = io.StringIO()
        try:
            rc = handle_limits(test_csv, args_lim_match)
            out_lim = sys.stdout.getvalue().strip()
        finally:
            sys.stdout = old_stdout

        assert rc == 0
        assert out_lim == "1"
        with open(test_csv, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 1
        assert rows[0]["initial_limit"] == "1.55"
        assert rows[0]["final_limit"] == "1.50"
        print("  [PASS] limits on match")

        # 3. Limits on no match
        args_lim_nomatch = argparse.Namespace(
            ticker="MSFT",
            expiry="2026-12-18",
            short="400",
            long="390",
            initial="3.20",
            final=None,
            notes=None,
        )
        sys.stdout = io.StringIO()
        try:
            rc = handle_limits(test_csv, args_lim_nomatch)
            out_nomatch = sys.stdout.getvalue().strip()
        finally:
            sys.stdout = old_stdout

        assert rc == 0
        assert out_nomatch == "2"
        with open(test_csv, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 2
        assert rows[1]["id"] == "2"
        assert rows[1]["ticker"] == "MSFT"
        assert rows[1]["source"] == "manual"
        assert rows[1]["initial_limit"] == "3.20"
        print("  [PASS] limits on no match")

        # 4. Fill idempotence
        # First fill on AAPL
        args_fill = argparse.Namespace(
            ticker="AAPL",
            expiry="2026-12-18",
            short="150",
            long="145",
            fill_credit="1.52",
            contracts="3",
            notes="filled order",
        )
        sys.stdout = io.StringIO()
        try:
            rc = handle_fill(test_csv, args_fill)
            out_fill1 = sys.stdout.getvalue().strip()
        finally:
            sys.stdout = old_stdout

        assert rc == 0
        assert out_fill1 == "1"
        with open(test_csv, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert rows[0]["fill_credit"] == "1.52"
        assert rows[0]["fill_recorded_at_utc"] != ""

        # Second fill on AAPL (idempotence)
        sys.stdout = io.StringIO()
        try:
            rc = handle_fill(test_csv, args_fill)
            out_fill2 = sys.stdout.getvalue().strip()
        finally:
            sys.stdout = old_stdout

        assert rc == 0
        assert out_fill2 == "already recorded"
        print("  [PASS] fill idempotence")

        # 5. Fill with no prior row
        args_fill_noprior = argparse.Namespace(
            ticker="NVDA",
            expiry="2026-12-18",
            short="120",
            long="115",
            fill_credit="1.20",
            contracts="2",
            notes=None,
        )
        sys.stdout = io.StringIO()
        try:
            rc = handle_fill(test_csv, args_fill_noprior)
            out_noprior = sys.stdout.getvalue().strip()
        finally:
            sys.stdout = old_stdout

        assert rc == 0
        assert out_noprior == "3"
        with open(test_csv, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 3
        r2 = rows[2]
        assert r2["id"] == "3"
        assert r2["ticker"] == "NVDA"
        assert r2["source"] == "exit-guard"
        assert r2["fill_credit"] == "1.20"
        assert r2["fill_recorded_at_utc"] != ""
        print("  [PASS] fill with no prior row")

        # 6. Validation refusals
        refusals = [
            ("negative price", lambda: validate_price("-1.0", "price")),
            ("non-numeric price", lambda: validate_price("abc", "price")),
            ("bid > ask", lambda: validate_bid_ask(2.60, 2.50, "short")),
            ("short <= long strike", lambda: validate_strikes("140", "145")),
            ("short == long strike", lambda: validate_strikes("140", "140")),
            ("invalid expiry date format", lambda: validate_expiry("invalid")),
            ("invalid calendar date", lambda: validate_expiry("2026-02-31")),
            ("short month date", lambda: validate_expiry("2026-1-05")),
            ("lowercase ticker", lambda: validate_ticker("aapl")),
            ("too long ticker", lambda: validate_ticker("TOOLONGTICKER")),
            ("numeric ticker", lambda: validate_ticker("1234")),
            ("ticker with punctuation", lambda: validate_ticker("BRK.B")),
        ]

        old_stderr = sys.stderr
        for name, fn in refusals:
            sys.stderr = io.StringIO()
            try:
                fn()
                assert False, f"Expected validation failure for {name}"
            except SystemExit as e:
                err_msg = sys.stderr.getvalue()
                assert e.code == 2, f"{name}: expected exit code 2, got {e.code}"
                assert "Validation error:" in err_msg, f"{name}: expected 'Validation error:' in stderr, got {err_msg!r}"
            finally:
                sys.stderr = old_stderr
        print("  [PASS] validation refusals")

    print("ALL TESTS PASSED")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    # SUPPRESS: a subparser default of None would overwrite a --path given before the subcommand.
    common.add_argument("--path", type=str, default=argparse.SUPPRESS, help="Override fill_log.csv path")

    parser = argparse.ArgumentParser(description="ARIA Bull Put Spread Live Fill Log", parents=[common])
    parser.add_argument("--self-test", action="store_true", help="Run hermetic self-test suite")

    subparsers = parser.add_subparsers(dest="subcommand")

    # snapshot
    p_snap = subparsers.add_parser("snapshot", parents=[common], help="Record pre-order leg quotes snapshot")
    p_snap.add_argument("--ticker", required=True, help="Underlying ticker (1-6 uppercase letters)")
    p_snap.add_argument("--expiry", required=True, help="Spread expiration date (YYYY-MM-DD)")
    p_snap.add_argument("--short", required=True, help="Short put strike")
    p_snap.add_argument("--long", required=True, help="Long put strike")
    p_snap.add_argument("--short-bid", required=True, help="Short put bid quote")
    p_snap.add_argument("--short-ask", required=True, help="Short put ask quote")
    p_snap.add_argument("--long-bid", required=True, help="Long put bid quote")
    p_snap.add_argument("--long-ask", required=True, help="Long put ask quote")
    p_snap.add_argument("--suggested-limit", default=None, help="Suggested limit credit")
    p_snap.add_argument("--source", default="scan", help="Source identifier (default: scan)")
    p_snap.add_argument("--contracts", default=None, help="Contract quantity")
    p_snap.add_argument("--notes", default=None, help="Optional notes")

    # limits
    p_lim = subparsers.add_parser("limits", parents=[common], help="Record or update order limit prices")
    p_lim.add_argument("--ticker", required=True, help="Underlying ticker")
    p_lim.add_argument("--expiry", required=True, help="Spread expiration date (YYYY-MM-DD)")
    p_lim.add_argument("--short", required=True, help="Short put strike")
    p_lim.add_argument("--long", required=True, help="Long put strike")
    p_lim.add_argument("--initial", required=True, help="Initial limit price")
    p_lim.add_argument("--final", default=None, help="Final limit price")
    p_lim.add_argument("--notes", default=None, help="Optional notes")

    # fill
    p_fill = subparsers.add_parser("fill", parents=[common], help="Record execution fill credit")
    p_fill.add_argument("--ticker", required=True, help="Underlying ticker")
    p_fill.add_argument("--expiry", required=True, help="Spread expiration date (YYYY-MM-DD)")
    p_fill.add_argument("--short", required=True, help="Short put strike")
    p_fill.add_argument("--long", required=True, help="Long put strike")
    p_fill.add_argument("--fill-credit", required=True, help="Actual fill credit received")
    p_fill.add_argument("--contracts", default=None, help="Contracts filled")
    p_fill.add_argument("--notes", default=None, help="Optional notes")

    # show
    subparsers.add_parser("show", parents=[common], help="Print fill log CSV rows")

    return parser


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    if "--self-test" in argv:
        return run_self_tests()

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_tests()

    if not args.subcommand:
        parser.print_help(sys.stderr)
        return 2

    path = Path(args.path) if getattr(args, "path", None) else get_default_path()

    if args.subcommand == "snapshot":
        return handle_snapshot(path, args)
    elif args.subcommand == "limits":
        return handle_limits(path, args)
    elif args.subcommand == "fill":
        return handle_fill(path, args)
    elif args.subcommand == "show":
        return handle_show(path)
    else:
        parser.print_help(sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
