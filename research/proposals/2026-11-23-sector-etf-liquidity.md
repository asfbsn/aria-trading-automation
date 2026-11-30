# Experiment Proposal

## Run Metadata
- **Date**: 2026-11-23
- **Knob / Parameter Name**: universe addition of the 11 SPDR sector ETFs: XLB, XLC, XLE, XLF, XLI, XLK, XLP, XLRE, XLU, XLV, XLY
- **Track**: Development (measurement only, no live change)

---

## 1. Hypothesis

The sector ETFs pass the live liquidity gate far more often than the single-stock finalists. Both legs require ask minus bid at most $0.30 and put open interest at least 100, per prompts/bull-put-spread.md lines 263-292. At the same time, the bull put spread entry signal fires on them often enough to matter.

Mechanism: ETF option chains are much deeper than mid-cap stock chains.
Known counter-risk: ETFs have lower implied volatility. As a result, the credit often fails the R/R gate even when liquidity passes.

## 2. Parameter family

The parameter family is one fixed list of 11 tickers: XLB, XLC, XLE, XLF, XLI, XLK, XLP, XLRE, XLU, XLV, XLY. The study tests no other ETFs.
The study makes no change to any gate, threshold, or strike rule.

## 3. Search budget

The search budget contains two parts.

Part A tests historical signal frequency. It runs the existing bull signal engine (scripts/backtest/bps_signal_engine.py, strict 7-of-7 tier) once on the 11 ETFs using daily yfinance bars.

Part B takes live chain snapshots across 10 regular-hours sessions at about 12:30 ET. It executes read-only IBKR connector calls only. It pulls one put chain per ETF per session at the strikes the live prompt rule selects for the nearest expiry 21 to 45 days out. Part B runs manually in a separate session, never from cron, and never writes to state/ghost.

## 4. Objective tradeoff

The primary metric is the liquidity-gate pass rate across all ETF x session snapshots in Part B.
Secondary metrics include the R/R gate pass rate on the same snapshots, mid credit as a percent of width, and the Part A signal count per year per ETF.
A high liquidity pass rate with an R/R pass rate near zero is a negative result.

## 5. Cost model

The study computes no P&L, so no friction model applies.
The runner reports the displayed entry crossing cost for each snapshot: (mid credit minus natural credit) divided by mid credit. This matches the definition in ghost_cost_report.py.

## 6. Split boundaries

- Part A: 2023-01-01 to 2026-11-20, all explored history.
- Part B: The 10 sessions after the proposal commit date.
- No holdout exists.

## 7. Stopping rule

The baseline is the Ghost single-stock liquidity pass rate: 25 of 62 entries (40%) as of 2026-11-23.
PASS if the ETF liquidity pass rate reaches at least 80% and the R/R pass rate reaches at least 25% of snapshots.
REJECT if the liquidity pass rate falls below 50% or the R/R pass rate falls below 10%.
Anything between counts as insufficient evidence.

A PASS only permits a separate proposal to add ETFs to the Ghost shadow universe. It never changes the live universe directly.
Stop after the 10 sessions. Never extend because of the result.

## Outcome (2026-11-30): closed, rejected on Part A

Part A ran once (run 20261124T063659Z_447fcb682bff, commit 2ded0d7). The 11 ETFs produced 32 strict 7-of-7 entries from 2023-01-01 to 2026-11-20, about 8 a year (0.7 a month). XLE and XLRE produced none. The single-stock Ghost universe accrues about 12 liquid entries a month, so the ETFs cannot shorten the confirmation timeline in a material way, even at a 100% liquidity pass rate.

The owner closed the proposal on 2026-11-30. Part B was not built and never runs. This is an owner decision on Part A, not the Part B stopping rule, which was never reached. No live change.
