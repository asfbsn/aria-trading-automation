"""Backtests the Bear Call Spread entry rule (scripts/signal_core.py bear_entry_checks)
against historical OHLCV, using a vendored Black-Scholes options-portfolio engine
(see options_portfolio.py header for provenance).

Theoretical premiums, not real fills -- this checks whether the entry rule has
directional edge on the underlying, not exact live-fill economics.

Usage:
    python3 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    python3 run_bear_backtest.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

from options_portfolio import run_options_backtest
from bear_signal_engine import BearCallSpreadSignalEngine

TICKERS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "JPM", "V",
    "MA", "UNH", "HD", "PG", "KO", "XOM", "CVX", "JCI", "FCX", "CAT",
    "DE", "BA", "LMT", "NKE", "MCD", "DIS", "NFLX", "CRM", "ADBE", "ORCL",
    "CSCO", "AMD", "QCOM", "IBM", "WMT", "GS",
]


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
                    # yfinance returned flat (non-MultiIndex) columns for a
                    # >1-ticker request — raw.copy() would silently assign
                    # the SAME frame to every remaining code. CodeRabbit
                    # finding; not reachable with the fixed 36-ticker
                    # TICKERS list, but don't leave it able to happen.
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


def run_tier(tier_name: str, engine: BearCallSpreadSignalEngine, loader: YFLoader, run_dir: Path, config: dict):
    print(f"\n{'=' * 80}")
    print(f"RUNNING TIER: {tier_name}")
    print(f"{'=' * 80}")
    run_dir.mkdir(parents=True, exist_ok=True)
    metrics = run_options_backtest(config, loader, engine, run_dir)

    print("\n=== ENTRIES ===")
    for e in engine.entries:
        print(e)

    print("\n=== METRICS ===")
    print(metrics)

    trades_path = run_dir / "artifacts" / "trades.csv"
    stats = {
        "tier": tier_name,
        "spreads_opened": 0,
        "wins": 0,
        "win_rate_str": "0/0 = 0.0%",
        "win_rate": 0.0,
        "total_pnl": 0.0,
        "avg_pnl": 0.0,
        "max_drawdown": metrics.get("max_drawdown"),
        "sharpe": metrics.get("sharpe"),
    }
    if trades_path.exists() and trades_path.stat().st_size > 0:
        trades = pd.read_csv(trades_path)
        print("\n=== TRADES (raw legs) ===")
        print(trades.to_string())

        # Group leg-level trades into spread-level P&L by (code, entry_date)
        closes_only = trades[trades["side"].isin(["expire", "exercise", "early_exercise"])]
        grouped = closes_only.groupby(["code", "entry_date"])["pnl"].sum().reset_index()
        grouped = grouped.rename(columns={"pnl": "spread_pnl"})
        print("\n=== SPREAD-LEVEL P&L (short+long leg combined per trade) ===")
        print(grouped.to_string())

        n = len(grouped)
        wins = int((grouped["spread_pnl"] > 0).sum())
        total_pnl = float(grouped["spread_pnl"].sum())
        avg_pnl = float(grouped["spread_pnl"].mean()) if n else 0.0
        win_rate = (wins / n) if n else 0.0
        win_rate_str = f"{wins}/{n} = {win_rate:.1%}" if n else "0/0 = 0.0%"

        stats.update({
            "spreads_opened": n,
            "wins": wins,
            "win_rate_str": win_rate_str,
            "win_rate": win_rate,
            "total_pnl": total_pnl,
            "avg_pnl": avg_pnl,
        })
        print(f"\nSpreads opened: {n}")
        if n:
            print(f"Win rate: {win_rate_str}")
            print(f"Total P&L: {total_pnl:.2f}")
            print(f"Avg P&L per spread: {avg_pnl:.2f}")

    return stats


def apply_costs_and_regime(
    trades_df: pd.DataFrame,
    spy_close: pd.Series | pd.DataFrame,
) -> pd.DataFrame:
    """Computes spread-level P&L under zero, standard, and ghost friction,
    and classifies entry regime relative to SPY's 150-day SMA of closes.

    Returns one row per spread (code, entry_date) with:
      - entry_credit: per share, opening sell price minus opening buy price.
      - pnl_zero: spread P&L computed by the backtest engine.
      - pnl_standard: pnl_zero minus $5/leg at entry ($10/spread), minus $5/leg
        for any exit that is a rule-based close. Scaled by contract count.
      - pnl_ghost: pnl_zero minus 0.53 * entry_credit * 100 * contracts, minus
        the same exit friction as standard.
      - regime: 'below' if SPY close on the last trading day on or before entry_date
        is below its 150-day simple moving average of closes, else 'above'.
    """
    result_cols = [
        "code", "entry_date", "entry_credit", "pnl_zero",
        "pnl_standard", "pnl_ghost", "regime",
    ]
    if trades_df is None or trades_df.empty:
        return pd.DataFrame(columns=result_cols)

    # Normalize SPY close series and compute 150-day simple moving average
    if isinstance(spy_close, pd.DataFrame):
        if "close" in spy_close.columns:
            s_close = spy_close["close"]
        elif "Close" in spy_close.columns:
            s_close = spy_close["Close"]
        else:
            s_close = spy_close.iloc[:, 0]
    else:
        s_close = spy_close

    s_close = s_close.dropna().copy()
    s_close.index = pd.to_datetime(s_close.index)
    if getattr(s_close.index, "tz", None) is not None:
        s_close.index = s_close.index.tz_localize(None)
    s_close.index = s_close.index.normalize()
    s_close = s_close.sort_index()
    spy_sma150 = s_close.rolling(window=150).mean()

    # Exclude non-fill rows like rejected_margin
    valid_trades = trades_df[trades_df["side"] != "rejected_margin"].copy()
    if valid_trades.empty:
        return pd.DataFrame(columns=result_cols)

    records = []
    for (code, entry_date), group in valid_trades.groupby(["code", "entry_date"], sort=False):
        sell_rows = group[group["side"] == "sell"]
        buy_rows = group[group["side"] == "buy"]

        if sell_rows.empty or buy_rows.empty:
            continue

        sell_price = float(sell_rows.iloc[0]["price"])
        buy_price = float(buy_rows.iloc[0]["price"])
        entry_credit = sell_price - buy_price

        contracts = int(abs(sell_rows.iloc[0]["qty"]))
        if contracts <= 0:
            contracts = 1

        exit_rows = group[group["side"].isin(["expire", "exercise", "early_exercise", "close"])]
        if not exit_rows.empty:
            pnl_zero = float(exit_rows["pnl"].sum())
        else:
            pnl_zero = float(group["pnl"].sum())

        # In options_portfolio.py, rule-based closes have side == 'close'.
        # Expiry ('expire') and exercise ('exercise', 'early_exercise') pay nothing.
        close_rows = group[group["side"] == "close"]
        num_close_legs = len(close_rows)
        exit_friction = num_close_legs * 5.0 * contracts

        entry_friction_std = 2 * 5.0 * contracts
        pnl_standard = pnl_zero - entry_friction_std - exit_friction

        entry_friction_ghost = 0.53 * entry_credit * 100.0 * contracts
        pnl_ghost = pnl_zero - entry_friction_ghost - exit_friction

        # Determine SPY regime at entry date
        entry_dt = pd.to_datetime(entry_date)
        if getattr(entry_dt, "tzinfo", None) is not None:
            entry_dt = entry_dt.tz_localize(None)
        entry_dt = entry_dt.normalize()

        past_spy = s_close.loc[s_close.index <= entry_dt]
        if past_spy.empty:
            regime = "above"
        else:
            last_date = past_spy.index[-1]
            close_val = float(s_close.loc[last_date])
            sma_val = float(spy_sma150.loc[last_date])
            if np.isnan(sma_val):
                regime = "above"
            elif close_val < sma_val:
                regime = "below"
            else:
                regime = "above"

        records.append({
            "code": code,
            "entry_date": entry_date,
            "entry_credit": round(entry_credit, 4),
            "pnl_zero": round(pnl_zero, 4),
            "pnl_standard": round(pnl_standard, 4),
            "pnl_ghost": round(pnl_ghost, 4),
            "regime": regime,
        })

    out_df = pd.DataFrame(records, columns=result_cols)
    if not out_df.empty:
        out_df["_sort_dt"] = pd.to_datetime(out_df["entry_date"])
        out_df = out_df.sort_values(by=["_sort_dt", "code"]).drop(columns=["_sort_dt"]).reset_index(drop=True)
    return out_df


def compute_split_metrics(pnl_series: pd.Series) -> dict:
    n = len(pnl_series)
    if n == 0:
        return {
            "spread_count": 0,
            "avg_pnl": 0.0,
            "win_rate": 0.0,
            "worst_single_spread": 0.0,
            "max_drawdown": 0.0,
            "notes": "insufficient evidence",
        }
    avg_pnl = float(pnl_series.mean())
    win_rate = float((pnl_series > 0).sum() / n)
    worst_spread = float(pnl_series.min())

    cum = np.array([0.0] + list(pnl_series.cumsum()))
    peak = np.maximum.accumulate(cum)
    max_dd = float((cum - peak).min())
    notes = "insufficient evidence" if n < 30 else ""

    return {
        "spread_count": n,
        "avg_pnl": round(avg_pnl, 2),
        "win_rate": round(win_rate, 4),
        "worst_single_spread": round(worst_spread, 2),
        "max_drawdown": round(max_dd, 2),
        "notes": notes,
    }


def print_costs_regime_table(window_name: str, summary_df: pd.DataFrame):
    print(f"\n\n{'=' * 110}")
    print(f"COSTS & REGIME SUMMARY: {window_name}")
    print(f"{'=' * 110}")
    header = f"{'Tier':<18} | {'Cost Level':<12} | {'Split':<8} | {'Count':<7} | {'Avg P&L':<10} | {'Win Rate':<10} | {'Worst':<10} | {'Max DD':<10} | {'Notes'}"
    print(header)
    print("-" * len(header))
    for _, row in summary_df.iterrows():
        wr_str = f"{row['win_rate']:.1%}" if row['spread_count'] > 0 else "0.0%"
        print(
            f"{row['tier']:<18} | {row['cost_level']:<12} | {row['split']:<8} | "
            f"{row['spread_count']:<7} | {row['avg_pnl']:<10.2f} | {wr_str:<10} | "
            f"{row['worst_single_spread']:<10.2f} | {row['max_drawdown']:<10.2f} | {row['notes']}"
        )
    print(f"{'=' * 110}\n")


def print_comparison_table(window_name: str, all_stats: list[dict]):
    print(f"\n\n{'=' * 100}")
    print(f"FINAL COMPARISON: {window_name}")
    print("CURRENT (ALL-7) vs STRUCTURAL + 2-OF-3")
    print(f"{'=' * 100}")
    col_w = 24
    header = f"{'Metric':<25}" + "".join(f" | {s['tier']:<{col_w}}" for s in all_stats)
    print(header)
    print("-" * len(header))

    def fmt(v, spec):
        return f"{v:{spec}}" if v is not None else "N/A"

    rows = [
        ("Spreads opened", lambda s: str(s["spreads_opened"])),
        ("Win rate", lambda s: s["win_rate_str"]),
        ("Total P&L ($)", lambda s: fmt(s["total_pnl"], ".2f")),
        ("Avg P&L per spread ($)", lambda s: fmt(s["avg_pnl"], ".2f")),
        ("Max Drawdown", lambda s: fmt(s["max_drawdown"], ".6f")),
        ("Sharpe", lambda s: fmt(s["sharpe"], ".4f")),
    ]
    for label, fn in rows:
        print(f"{label:<25}" + "".join(f" | {fn(s):<{col_w}}" for s in all_stats))
    print(f"{'=' * 100}")


def main():
    loader = YFLoader()
    base_run_dir = Path(__file__).parent / "run_out_bear"
    base_run_dir.mkdir(exist_ok=True)

    windows = [
        ("WINDOW A (Apples-to-Apples: 2023-07-26 to 2026-07-26)", "2023-07-26", "2026-07-26", "window_a"),
        ("WINDOW B (2022 Drawdown: 2022-01-01 to 2026-07-26)", "2022-01-01", "2026-07-26", "window_b"),
    ]

    tiers = [
        ("current", {}),
        ("structural_2of3", {"min_structural": 4, "min_confirm": 2}),
    ]

    for window_label, start_date, end_date, window_folder in windows:
        config = {
            "codes": TICKERS,
            "start_date": start_date,
            "end_date": end_date,
            "initial_cash": 100_000,
            "commission": 0.0,
            "options_config": {
                "risk_free_rate": 0.045,
                "contract_multiplier": 100.0,
                "exercise_style": "american",
                # Flat skew for calls: single-name equity OTM calls do not trade
                # at rich skew premium like OTM puts do.
                "iv_skew": 0.0,
                "iv_curvature": 0.05,
            },
        }

        window_stats = []
        for name, kwargs in tiers:
            engine = BearCallSpreadSignalEngine(**kwargs)
            tier_run_dir = base_run_dir / window_folder / name
            window_stats.append(run_tier(name, engine, loader, tier_run_dir, config))

        # Fetch SPY daily closes once per window (300 calendar days before window start for warmup)
        window_start_dt = pd.to_datetime(start_date)
        spy_start = str((window_start_dt - pd.Timedelta(days=300)).date())
        spy_data = loader.fetch(["SPY"], spy_start, end_date)
        if "SPY" not in spy_data or spy_data["SPY"].empty:
            raise RuntimeError(f"Failed to fetch SPY data for window {window_folder}")
        spy_close = spy_data["SPY"]["close"]

        # Compute costs and regime summary
        summary_records = []
        cost_levels = [
            ("zero", "pnl_zero"),
            ("standard", "pnl_standard"),
            ("ghost", "pnl_ghost"),
        ]
        splits = ["all", "below", "above"]

        for name, _ in tiers:
            tier_run_dir = base_run_dir / window_folder / name
            trades_path = tier_run_dir / "artifacts" / "trades.csv"
            if trades_path.exists() and trades_path.stat().st_size > 0:
                trades_df = pd.read_csv(trades_path)
            else:
                trades_df = pd.DataFrame()

            spreads_df = apply_costs_and_regime(trades_df, spy_close)

            for cost_name, pnl_col in cost_levels:
                for split_name in splits:
                    if split_name == "all":
                        sub = spreads_df
                    elif split_name == "below":
                        sub = spreads_df[spreads_df["regime"] == "below"]
                    else:
                        sub = spreads_df[spreads_df["regime"] == "above"]

                    pnl_series = (
                        sub.sort_values(by="entry_date")[pnl_col]
                        if not sub.empty
                        else pd.Series(dtype=float)
                    )
                    m = compute_split_metrics(pnl_series)
                    summary_records.append({
                        "tier": name,
                        "cost_level": cost_name,
                        "split": split_name,
                        "spread_count": m["spread_count"],
                        "avg_pnl": m["avg_pnl"],
                        "win_rate": m["win_rate"],
                        "worst_single_spread": m["worst_single_spread"],
                        "max_drawdown": m["max_drawdown"],
                        "notes": m["notes"],
                    })

        summary_df = pd.DataFrame(summary_records)
        summary_out_path = base_run_dir / window_folder / "summary_costs_regime.csv"
        summary_df.to_csv(summary_out_path, index=False)
        print_costs_regime_table(window_label, summary_df)
        print_comparison_table(window_label, window_stats)


def run_self_test():
    print("=== SELF-TEST: run_bear_backtest.py ===")

    # Hermetic synthetic SPY series: 200 business days
    spy_dates = pd.date_range("2023-01-01", periods=200, freq="B")
    prices = [400.0] * 200
    # Day 160: price 350.0 (below 400.0 SMA150)
    # Day 170: price 450.0 (above SMA150)
    prices[160] = 350.0
    prices[170] = 450.0
    spy_close = pd.Series(prices, index=spy_dates)

    date_below = str(spy_dates[160].date())
    date_above = str(spy_dates[170].date())

    trades_data = [
        # Spread 1: AAPL on date_below -> regime 'below', expire exit, qty=1
        {"timestamp": date_below, "code": "AAPL", "option_type": "call", "strike": 190.0, "expiry": "2023-09-15", "side": "sell", "price": 3.00, "qty": -1, "pnl": 0.0, "entry_date": date_below},
        {"timestamp": date_below, "code": "AAPL", "option_type": "call", "strike": 200.0, "expiry": "2023-09-15", "side": "buy", "price": 1.00, "qty": 1, "pnl": 0.0, "entry_date": date_below},
        {"timestamp": "2023-09-15", "code": "AAPL", "option_type": "call", "strike": 190.0, "expiry": "2023-09-15", "side": "expire", "price": 0.0, "qty": -1, "pnl": 300.0, "entry_date": date_below},
        {"timestamp": "2023-09-15", "code": "AAPL", "option_type": "call", "strike": 200.0, "expiry": "2023-09-15", "side": "expire", "price": 0.0, "qty": 1, "pnl": -100.0, "entry_date": date_below},

        # Spread 2: MSFT on date_above -> regime 'above', rule-based close exit, qty=2
        {"timestamp": date_above, "code": "MSFT", "option_type": "call", "strike": 320.0, "expiry": "2023-09-29", "side": "sell", "price": 5.00, "qty": -2, "pnl": 0.0, "entry_date": date_above},
        {"timestamp": date_above, "code": "MSFT", "option_type": "call", "strike": 330.0, "expiry": "2023-09-29", "side": "buy", "price": 2.00, "qty": 2, "pnl": 0.0, "entry_date": date_above},
        {"timestamp": "2023-09-20", "code": "MSFT", "option_type": "call", "strike": 320.0, "expiry": "2023-09-29", "side": "close", "price": 2.00, "qty": -2, "pnl": 600.0, "entry_date": date_above},
        {"timestamp": "2023-09-20", "code": "MSFT", "option_type": "call", "strike": 330.0, "expiry": "2023-09-29", "side": "close", "price": 1.00, "qty": 2, "pnl": -200.0, "entry_date": date_above},

        # Unfilled / margin rejected row -> must be ignored
        {"timestamp": date_above, "code": "NVDA", "option_type": "", "strike": 0.0, "expiry": "", "side": "rejected_margin", "price": 0.0, "qty": 0, "pnl": 0.0, "entry_date": date_above},
    ]
    trades_df = pd.DataFrame(trades_data)

    res = apply_costs_and_regime(trades_df, spy_close)
    print("apply_costs_and_regime output:")
    print(res.to_string())

    assert len(res) == 2, f"Expected 2 spreads, got {len(res)}"

    # Check Spread 1 (AAPL, date_below)
    row_aapl = res[res["code"] == "AAPL"].iloc[0]
    assert row_aapl["entry_credit"] == 2.00, f"Expected credit 2.00, got {row_aapl['entry_credit']}"
    assert row_aapl["pnl_zero"] == 200.0, f"Expected pnl_zero 200.0, got {row_aapl['pnl_zero']}"
    # Standard: 200 - (2 * 5.0 * 1) = 190.0 (expire exit pays 0)
    assert row_aapl["pnl_standard"] == 190.0, f"Expected pnl_standard 190.0, got {row_aapl['pnl_standard']}"
    # Ghost: 200 - (0.53 * 2.00 * 100 * 1) = 200 - 106 = 94.0
    assert row_aapl["pnl_ghost"] == 94.0, f"Expected pnl_ghost 94.0, got {row_aapl['pnl_ghost']}"
    assert row_aapl["regime"] == "below", f"Expected regime 'below', got {row_aapl['regime']}"

    # Check Spread 2 (MSFT, date_above, qty=2)
    row_msft = res[res["code"] == "MSFT"].iloc[0]
    assert row_msft["entry_credit"] == 3.00, f"Expected credit 3.00, got {row_msft['entry_credit']}"
    assert row_msft["pnl_zero"] == 400.0, f"Expected pnl_zero 400.0, got {row_msft['pnl_zero']}"
    # Standard: 400 - (2 entry legs * 5 * 2 contracts = 20) - (2 close legs * 5 * 2 contracts = 20) = 360.0
    assert row_msft["pnl_standard"] == 360.0, f"Expected pnl_standard 360.0, got {row_msft['pnl_standard']}"
    # Ghost: 400 - (0.53 * 3.00 * 100 * 2 = 318.0) - (20 exit friction) = 62.0
    assert row_msft["pnl_ghost"] == 62.0, f"Expected pnl_ghost 62.0, got {row_msft['pnl_ghost']}"
    assert row_msft["regime"] == "above", f"Expected regime 'above', got {row_msft['regime']}"

    # Verify metrics helper
    m_insuf = compute_split_metrics(pd.Series([10.0, 20.0]))
    assert m_insuf["notes"] == "insufficient evidence"
    assert m_insuf["spread_count"] == 2
    assert m_insuf["avg_pnl"] == 15.0
    assert m_insuf["win_rate"] == 1.0
    assert m_insuf["worst_single_spread"] == 10.0
    assert m_insuf["max_drawdown"] == 0.0

    m_dd = compute_split_metrics(pd.Series([100.0, -150.0, 20.0]))
    assert m_dd["worst_single_spread"] == -150.0
    assert m_dd["max_drawdown"] == -150.0

    print("ALL ASSERTS PASSED: entry_credit, all 3 cost levels, both regimes, scaling, and metrics.")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        run_self_test()
    else:
        main()
