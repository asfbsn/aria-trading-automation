"""Sector ETF Bull Put Spread historical signal count runner.

Evaluates BullPutSpreadSignalEngine at the strict 7-of-7 tier on 11 SPDR sector
ETFs (XLB, XLC, XLE, XLF, XLI, XLK, XLP, XLRE, XLU, XLV, XLY).
Loads bars from 2022-03-01 to warm the 150-day EMA/SMA indicators, and counts
entries dated 2023-01-01 to 2026-11-20 per calendar year, reporting total and
average per full year (2023, 2024, 2025).

Usage:
    python3 run_etf_signal_counts.py
    python3 run_etf_signal_counts.py --self-test
"""
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import yfinance as yf

from bps_signal_engine import BullPutSpreadSignalEngine
from options_portfolio import run_options_backtest

TICKERS = [
    "XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY"
]
START_DATE = "2022-03-01"
FILTER_START = "2023-01-01"
FILTER_END = "2026-11-20"
FULL_YEARS = (2023, 2024, 2025)


class YFLoader:
    def __init__(self):
        self._cache = {}

    def fetch(self, codes, start, end):
        key = (tuple(sorted(codes)), start, end)
        if key in self._cache:
            return self._cache[key]
        data_map = {}
        raw = yf.download(
            codes, start=start, end=end, progress=False, auto_adjust=True,
            group_by="ticker", threads=True,
        )
        for code in codes:
            try:
                if isinstance(raw.columns, pd.MultiIndex):
                    df = raw[code].copy()
                elif len(codes) == 1:
                    df = raw.copy()
                else:
                    print(f"WARN: unexpected flat columns for {code}", file=sys.stderr)
                    continue
            except KeyError:
                print(f"WARN: no data for {code}", file=sys.stderr)
                continue
            if df is None or df.empty or df["Close"].dropna().empty:
                print(f"WARN: no data for {code}", file=sys.stderr)
                continue
            df = df.rename(columns={
                "Open": "open", "High": "high", "Low": "low",
                "Close": "close", "Volume": "volume",
            })
            df.index = pd.to_datetime(df.index)
            df = df[["open", "high", "low", "close", "volume"]].dropna()
            data_map[code] = df
        self._cache[key] = data_map
        return data_map


def count_signals(
    entries: List[Dict[str, Any]],
    tickers: List[str] = TICKERS,
    start_date: str = FILTER_START,
    end_date: str = FILTER_END,
    full_years: tuple[int, ...] = FULL_YEARS,
) -> pd.DataFrame:
    """Filters entries to [start_date, end_date] and aggregates counts by calendar
    year, total, and average per full year for each ticker.
    """
    filtered = [e for e in entries if start_date <= str(e.get("date", "")) <= end_date]

    counts: Dict[str, Dict[str, int]] = {t: defaultdict(int) for t in tickers}
    for e in filtered:
        code = e.get("code")
        date_str = str(e.get("date", ""))
        if code in counts and date_str:
            year = str(pd.to_datetime(date_str).year)
            counts[code][year] += 1

    years = ["2023", "2024", "2025", "2026"]
    rows = []
    for t in tickers:
        row = {"ticker": t}
        for y in years:
            row[y] = counts[t].get(y, 0)
        row["total"] = sum(row[y] for y in years)
        num_full = len(full_years)
        full_sum = sum(row[str(y)] for y in full_years)
        row["avg_per_full_year"] = round(full_sum / num_full, 2) if num_full > 0 else 0.0
        rows.append(row)

    total_row = {"ticker": "TOTAL"}
    for y in years:
        total_row[y] = sum(r[y] for r in rows)
    total_row["total"] = sum(total_row[y] for y in years)
    num_full = len(full_years)
    total_full_sum = sum(total_row[str(y)] for y in full_years)
    total_row["avg_per_full_year"] = round(total_full_sum / num_full, 2) if num_full > 0 else 0.0
    rows.append(total_row)

    return pd.DataFrame(rows)


def print_signal_counts_table(df: pd.DataFrame):
    print(f"\n{'=' * 75}")
    print("SECTOR ETF BPS SIGNAL COUNTS (Strict 7-of-7 Tier)")
    print(f"Date Filter: {FILTER_START} to {FILTER_END}")
    print(f"{'=' * 75}")
    header = f"{'Ticker':<10} | {'2023':<6} | {'2024':<6} | {'2025':<6} | {'2026':<6} | {'Total':<6} | {'Avg Full Year':<14}"
    print(header)
    print("-" * len(header))
    for _, row in df.iterrows():
        print(
            f"{row['ticker']:<10} | {row['2023']:<6} | {row['2024']:<6} | "
            f"{row['2025']:<6} | {row['2026']:<6} | {row['total']:<6} | {row['avg_per_full_year']:<14.2f}"
        )
    print(f"{'=' * 75}\n")


def run_self_test():
    print("=== SELF-TEST: run_etf_signal_counts.py ===")

    synthetic_entries = [
        # Outside date range (before 2023-01-01)
        {"code": "XLK", "date": "2022-04-15"},
        {"code": "XLK", "date": "2022-12-31"},
        {"code": "XLF", "date": "2022-10-01"},
        # Boundary start
        {"code": "XLK", "date": "2023-01-01"},
        # 2023 inside
        {"code": "XLK", "date": "2023-05-12"},
        {"code": "XLC", "date": "2023-08-20"},
        # 2024
        {"code": "XLK", "date": "2024-03-10"},
        {"code": "XLC", "date": "2024-11-05"},
        # 2025
        {"code": "XLK", "date": "2025-01-22"},
        {"code": "XLK", "date": "2025-06-18"},
        {"code": "XLK", "date": "2025-09-09"},
        # 2026 inside
        {"code": "XLK", "date": "2026-02-14"},
        # Boundary end
        {"code": "XLC", "date": "2026-11-20"},
        # Outside date range (after 2026-11-20)
        {"code": "XLK", "date": "2026-11-21"},
        {"code": "XLF", "date": "2026-12-31"},
    ]

    df = count_signals(
        synthetic_entries,
        tickers=TICKERS,
        start_date="2023-01-01",
        end_date="2026-11-20",
        full_years=(2023, 2024, 2025),
    )

    print("count_signals output:")
    print(df.to_string())

    assert len(df) == len(TICKERS) + 1, f"Expected {len(TICKERS) + 1} rows, got {len(df)}"

    # Assert XLK counts
    xlk_row = df[df["ticker"] == "XLK"].iloc[0]
    assert xlk_row["2023"] == 2, f"XLK 2023 expected 2, got {xlk_row['2023']}"
    assert xlk_row["2024"] == 1, f"XLK 2024 expected 1, got {xlk_row['2024']}"
    assert xlk_row["2025"] == 3, f"XLK 2025 expected 3, got {xlk_row['2025']}"
    assert xlk_row["2026"] == 1, f"XLK 2026 expected 1, got {xlk_row['2026']}"
    assert xlk_row["total"] == 7, f"XLK total expected 7, got {xlk_row['total']}"
    assert xlk_row["avg_per_full_year"] == 2.0, f"XLK avg expected 2.0, got {xlk_row['avg_per_full_year']}"

    # Assert XLC counts
    xlc_row = df[df["ticker"] == "XLC"].iloc[0]
    assert xlc_row["2023"] == 1
    assert xlc_row["2024"] == 1
    assert xlc_row["2025"] == 0
    assert xlc_row["2026"] == 1
    assert xlc_row["total"] == 3
    assert xlc_row["avg_per_full_year"] == 0.67

    # Assert XLF: 2022 and late 2026 entries filtered out -> all 0
    xlf_row = df[df["ticker"] == "XLF"].iloc[0]
    assert xlf_row["total"] == 0
    assert xlf_row["avg_per_full_year"] == 0.0

    # Assert TOTAL row
    total_row = df[df["ticker"] == "TOTAL"].iloc[0]
    assert total_row["2023"] == 3
    assert total_row["2024"] == 2
    assert total_row["2025"] == 3
    assert total_row["2026"] == 2
    assert total_row["total"] == 10
    assert total_row["avg_per_full_year"] == 2.67

    print("ALL ASSERTS PASSED: count_signals, year counts, totals, date filters, and full-year averages.")


def main():
    loader = YFLoader()
    run_dir = Path(__file__).parent / "run_out_etf"
    run_dir.mkdir(parents=True, exist_ok=True)

    config = {
        "codes": TICKERS,
        "start_date": START_DATE,
        "end_date": FILTER_END,
        "initial_cash": 100_000,
        "commission": 0.0,
        "options_config": {
            "risk_free_rate": 0.045,
            "contract_multiplier": 100.0,
            "exercise_style": "american",
            "iv_skew": -0.15,
            "iv_curvature": 0.05,
        },
    }

    # Strict 7-of-7 tier: min_structural=4 (all 4 structural keys), min_confirm=3 (all 3 confirm keys)
    engine = BullPutSpreadSignalEngine(min_structural=4, min_confirm=3)
    _metrics = run_options_backtest(config, loader, engine, run_dir)

    counts_df = count_signals(
        engine.entries,
        tickers=TICKERS,
        start_date=FILTER_START,
        end_date=FILTER_END,
        full_years=FULL_YEARS,
    )

    out_csv = run_dir / "signal_counts.csv"
    counts_df.to_csv(out_csv, index=False)
    print_signal_counts_table(counts_df)
    print(f"Saved signal counts to {out_csv}")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        run_self_test()
    else:
        main()
