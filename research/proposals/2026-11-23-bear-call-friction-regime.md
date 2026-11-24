# Experiment Proposal

## Run Metadata
- **Date**: 2026-11-23
- **Knob / Parameter Name**: bear call spread entry tier (current strict vs structural_2of3) under explicit friction, split by market regime
- **Track**: Development (explored 2023-2026 history, never confirmation)

---

## 1. Hypothesis

In regimes where SPY closes below its 150-day SMA, a bear call spread earns a positive average P&L per spread after friction. The engine places the short call at MA150 rounded up, per scripts/backtest/bear_signal_engine.py. Price below a falling MA150 acts as resistance. Therefore, calls struck at MA150 expire worthless more often.

Prior evidence exists. We state it here so the result is not mistaken for new work. Commit 1393771 (2026-08-31) ran this engine with commission 0.0 and no slippage.
Window A covers 2023-07-26 to 2026-07-26. In Window A, the current tier produced 12 spreads, -$129.38 average P&L, and Sharpe -0.65. The structural_2of3 tier produced 77 spreads, +$32.83 average P&L, and Sharpe 0.45.
Window B covers 2022-01-01 to 2026-07-26. In Window B, the current tier produced 22 spreads and -$122.58 average P&L. The structural_2of3 tier produced 140 spreads, +$3.84 average P&L, and Sharpe 0.06.
Under standard ARIA friction ($20 per spread round trip, see section 5), Window B structural_2of3 is already negative before this run.
This test adds two new pieces of information. First, it wires friction directly into the engine. Second, it splits results by the SPY-below-MA150 regime. The earlier run did not report this split.

## 2. Parameter family

- Tier: current, structural_2of3
- Cost level: zero, standard, ghost-stressed
- Window: Window A, Window B
- Regime split: all days, SPY below MA150 at entry, SPY above MA150 at entry

This experiment does not tune parameters. Strike math, DTE, width, and iv_skew stay as committed in bear_signal_engine.py.

## 3. Search budget

The search budget consists of 12 evaluations: 2 tiers x 3 cost levels x 2 windows. The runner reports each evaluation across the 3 regime splits. The test evaluates no further configurations.

## 4. Objective tradeoff

The primary metric is average P&L per spread after standard friction in the SPY-below-MA150 split of Window B.
Secondary metrics include spread count, win rate, worst single spread, and max drawdown of the cumulative P&L series.
A higher Sharpe with fewer than 30 spreads in a split counts as insufficient evidence.

## 5. Cost model

- Zero: commission 0.0, as committed.
- Standard: per friction_analyzer_v2.py, $0.05 per share per leg at entry and at every rule-based exit. No friction applies at expiry settlement. This cost equals $5 per leg, up to $20 per spread.
- Ghost-stressed: entry crossing cost equals 53% of mid credit. This value matches the median entry-side crossing cost of accepted Ghost entries (n=59, 2026-11-18, ghost_cost_report.py). Standard exit friction applies on top of this entry cost.

Black-Scholes prices remain synthetic. This synthetic pricing overstates fill quality for calls with no real quotes.

## 6. Split boundaries

- Window A: 2023-07-26 to 2026-07-26.
- Window B: 2022-01-01 to 2026-07-26.
- No holdout exists. Both windows are explored history.

## 7. Stopping rule

Reject the bear side for further work if structural_2of3 average P&L per spread under standard friction is at or below $0 in the SPY-below-MA150 split of Window B. Reject also if that split has fewer than 30 spreads (insufficient evidence).

Otherwise, the outcome is "worth a Ghost shadow test". This outcome never authorizes a live change. Live gates do not change from this test in any outcome.

The run consists of one execution through research/registration_runner.py. A rerun after seeing results requires a new proposal.
