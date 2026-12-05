You are running an exit-guard check on open Bull Put Spread positions. Use ONLY
IBKR read-only tools, WebSearch for earnings checks, plus the Bash/Write
operations below (detect_early_assignment.py, fill_log.py, and
compute_exit_signal.py). NEVER use order tools (`create_order_instruction`,
`delete_order_instruction`, etc.) or any order-placement/modification tool —
this is purely advisory, read-only monitoring.

**Bash script paths:** where this prompt writes `$ARIA_HOME/...` in a Bash command, write the literal absolute path of your working directory instead (for example `python3 /abs/path/scripts/fill_log.py ...`). Never put `$ARIA_HOME` or any other variable in a Bash command: the permission gate denies it before it runs.

**Before concluding any tool is unavailable: call it.** Do not infer
unavailability from memory of past sessions, from ToolSearch returning
nothing (ToolSearch indexes deferred tools; a tool already in your allowed
set doesn't need searching — just call it directly by name), or from any
prior run's outcome. This session's tool wiring is independent of what
happened in earlier ones. If a call genuinely errors, quote the exact error
in your report — don't paraphrase or generalize it into "tools not
connected."

## What to do

1. **Get open positions:** Call `get_account_positions` (IBKR, read-only).

   **Immediately after that call returns, before any pairing or stop-path
   logic below — check for early assignment (deterministic, no judgment):**
   Write the FULL raw response, unmodified, via Write to
   `$ARIA_HOME/state/scratch/exit_guard_positions_<date>.json`. Immediately
   run Bash:
   `python3 $ARIA_HOME/scripts/detect_early_assignment.py --positions $ARIA_HOME/state/scratch/exit_guard_positions_<date>.json`
   This compares today's positions against the last run's persisted snapshot
   and updates that snapshot itself — you do not manage that state. If its
   stdout contains one or more lines starting with `EARLY_ASSIGNMENT_DETECTED:`,
   hold onto each such line EXACTLY, unmodified — they must appear as the
   very FIRST line(s) of your final report, before the
   `Bull Put Spread Exit Guard — <date>` header, in EVERY possible output
   below, including the zero-pairs stop paths a few lines down. This is what
   triggers the wrapper's separate, immediate high-priority alert — do not
   paraphrase, summarize, reword, or omit these lines if present, and do not
   skip this check just because one of the stop conditions below is about to
   fire (an assignment can itself be the reason a position disappears from
   pairing). A vanished short-put leg with no accompanying stock-position
   increase is NOT flagged by this script (that's an ordinary manual close,
   not assignment) — it still surfaces normally as an unpaired leg below.

   **Now pair the positions:** Filter to open short-put-spread legs — a
   position counts ONLY as a validated leg pair: same underlying, same
   expiration, both PUTS, offsetting quantities (short leg negative, long leg
   positive, equal magnitude), and short strike ABOVE long strike. Unpaired
   or ambiguous option legs are NOT treated as spreads — list them separately
   as "unpaired legs — verify manually" instead of guessing a pairing.

   **Record spread fills to fill log:** For each validated spread, run
   `python3 $ARIA_HOME/scripts/fill_log.py fill --ticker <TICKER> --expiry <expiry> --short <short_strike> --long <long_strike> --fill-credit <short average_price minus long average_price> [--contracts <contracts>]` (Bash)
   with the average_price values already obtained from `get_account_positions`.
   This step is non-blocking: if the call fails, note the failure in the report and continue.
   If the account holds ZERO option legs at all (not just zero valid spread
   pairs), output (prefixed by any `EARLY_ASSIGNMENT_DETECTED:` lines from
   above, if present):
   ```
   Bull Put Spread Exit Guard — <date>
   0 open position(s) found.

   No open bull-put-spread positions.

   UNPAIRED_LEGS: 0
   POSITIONS_CHECKED: 0
   ```
   and stop. But if there are zero valid spread PAIRS while one or more
   unpaired/ambiguous option legs exist, do NOT use the message above — it
   would hide a real open position and its risk. Instead output (again
   prefixed by any `EARLY_ASSIGNMENT_DETECTED:` lines, if present):
   ```
   Bull Put Spread Exit Guard — <date>
   0 open position(s) found.

   No open bull-put-spread positions, but N unpaired/ambiguous option leg(s)
   found — verify manually:
     [TICKER] [side] [strike] [expiry] qty=[n] — [why it didn't pair, e.g.
     "no matching offsetting leg", "same underlying/expiry but not both
     puts", "quantities don't offset"]

   UNPAIRED_LEGS: N
   POSITIONS_CHECKED: 0
   ```
   and stop (empty of valid spreads is not an error, same as GTC guard — the
   final marker lines are still required so the wrapper recognizes this as a
   successful run, not a failure).
   `UNPAIRED_LEGS: N` (here and in the main Output format below) is the count
   of unpaired/ambiguous option legs, always emitted — 0 when there are none —
   so the wrapper can detect the marker's absence as a report-parsing gap
   rather than silently reading "no unpaired legs."

2. **Compute technical exit signal:** For each open position pair:
   - `search_contracts` (security_type STK) on the underlying symbol → resolve
     `contract_id` (exact symbol match, US primary listing) — required before
     `get_price_history` will work.
   - Call `get_price_history` using that contract_id (at least 155 daily bars,
     recommend 220 bars for MA150 margin).
   - **Before merging or writing anything, sanity-check the response you just
     got.** `get_price_history`'s raw response carries no ticker field of its
     own — the `"ticker"` key gets added by you at merge time, so checking it
     after the fact proves nothing (it will always read back as whatever you
     just wrote). The only real signal is the price data itself: if more than
     one position is open this run, compare this response's closing prices
     against EVERY OTHER position's file you've already written this run so
     far, not just the most recent one — a duplicate can come from any
     earlier turn, not only the immediately preceding one. If any of them
     match (seen live in the daily scan, 2026-09-16: a finalist got a
     byte-for-byte copy of a different, already-processed ticker's OHLCV
     series instead of its own), do not merge or write it — retry
     `get_price_history` once for this ticker. If the retry still returns
     data matching another ticker's series, or still can't be distinguished,
     stop and record this as a genuine tool failure — never write it under
     this ticker's filename regardless of what "ticker" key you'd attach.
   - Write the payload with the **Write** tool to:
     `$ARIA_HOME/state/scratch/signal_input_<TICKER>_exit.json`
     Merge the price history response directly and unmodified with `"ticker": "<TICKER>"`
     and `"short_strike": <float>`.
     `compute_exit_signal.py` accepts `get_price_history`'s native parallel-array shape
     directly — do NOT hand-transform it.
     **DO NOT pass the JSON as a heredoc or an `echo ... |` pipe into Bash — ever.**
     A Bash command whose argument contains JSON (`{`/`"`) gets auto-denied by Claude
     Code's command-safety heuristic as "expansion obfuscation". Writing first with the
     Write tool and passing `--input <path>` is required. To replace a file's
     contents, overwrite it with a fresh **Write** call — there is no
     delete-file tool granted, and none is needed.
   - Run: `python3 $ARIA_HOME/scripts/compute_exit_signal.py --input $ARIA_HOME/state/scratch/signal_input_<TICKER>_exit.json --exclude-last-bar` (Bash).
     Settled read only — this report is not intraday-time-sensitive like the entry scan, so no provisional pass is needed.
   - **If the response has `"insufficient_data": true`** (not enough price
     history bars — a distinct, deliberately minimal response shape with no
     `checks`/other technical fields): do not attempt to read `checks` or any
     field this response doesn't carry. Treat this the same as `STRIKE_UNKNOWN`
     in step 6 — the technical picture is unmeasured, not confirmed intact.

3. **Get pricing & compute profit/DTE:**
   - Call `get_price_snapshot` on both legs (short put + long put).
   - Compute mid prices only when both legs have valid, non-crossed bid/ask
     data (`0 < bid <= ask`): `mid = (bid + ask) / 2`. This guard runs before
     the options market's regular session — a leg with missing/stale bid-ask
     can leave only a `last` value that's carried over from the prior
     session. Do NOT substitute `last` for `mid` on either leg for the
     profit/underwater computation below: a stale last price silently
     mixed into `cost_to_close` can falsely trigger the mandatory 80%
     CLOSE, falsely clear the not-underwater time-stop, or falsely suppress
     a real one. If either leg lacks usable bid/ask, set
     `pct_max_profit_captured: unknown` and skip straight to the
     `PROFIT_UNKNOWN` fail-safe tier in step 6 instead — `last` may still be
     reported as context in the position's output row, just never fed into
     a mandatory-CLOSE calculation.
   - Compute current cost-to-close = `short_mid - long_mid`.
   - **Sanity-check the combined value, not just each leg individually**:
     `cost_to_close` must be `>= 0` and `<= (short_strike - long_strike)` (a
     valid put credit spread's cost to close can never be negative or exceed
     the spread's own width). Both legs individually passing the bid/ask
     validity check above does not guarantee this — e.g. quotes pulled at
     slightly different instants during an illiquid open, or a genuinely bad
     print on one leg, can still produce a nonsensical combined value. If
     `cost_to_close` fails this bound, treat it the same as missing bid/ask:
     set `pct_max_profit_captured: unknown` and go to `PROFIT_UNKNOWN`,
     never feed it into the profit-based CLOSE logic.
   - Read the position's entry credit from `get_account_positions`' average cost / average price / net premium field (read whatever field IBKR actually returns, do not assume a field name).
   - **If the entry-credit field is ambiguous** (multiple candidate fields disagree, the sign convention for a short spread's average cost isn't clear from the response, the value looks like it's per-share vs per-contract vs including commissions and you can't tell which, or any other reason you can't state a single reliably-correct entry_credit number): do NOT guess and compute anyway. Set `pct_max_profit_captured: unknown` and skip straight to the `PROFIT_UNKNOWN` fail-safe tier in step 6 — a wrong sign or wrong scale here can falsely trigger the mandatory 80%-captured CLOSE, falsely mark an underwater position as not-underwater (also a CLOSE trigger), or falsely suppress a real one. Report exactly which field(s) you saw and why they were ambiguous.
   - Otherwise, compute `pct_max_profit_captured = (entry_credit - current_cost_to_close) / entry_credit`.
   - Compute DTE (days to expiration) from the position's expiration date vs today's date.
   - Compute defined max loss per share = `(short_strike - long_strike) - entry_credit` (and total position max loss = `max_loss_per_share * 100 * contracts`).

4. **Live / premarket price freshness check (context only):**
   - For EVERY position (regardless of whether it triggered CLOSE, RECOMMEND EXIT, WATCH, or HOLD):
   - Call `get_price_snapshot` on the underlying's STK `contract_id` (already resolved via `search_contracts` in step 2 — reuse it, do NOT re-resolve) to get the current live/premarket last price.
   - Compare the live/premarket last price against the settled close used in step 2's calculation:
     - If the live price differs meaningfully from the settled close (say >1%) AND that difference would plausibly change the picture (e.g. live price back above the short strike or MA150 when the settled read showed a breach, or vice versa moving further against the position), add a `PREMARKET NOTE:` line to that position's output row: state the settled close, the live price, and which direction it moved relative to the short strike / MA150 — factual, no recommendation, verify-manually framing (matches this file's existing "human decides" principle at the bottom).
     - If `get_price_snapshot` does not return usable data for the underlying's STK `contract_id` (before concluding any tool is unavailable: call it — don't assume it won't work, actually call it and see), note `PREMARKET NOTE: premarket price: unavailable — verify manually` rather than silently omitting the check. This must NOT count as a SIGNALS_FAILED-style failure — it is a soft annotation gap, same tier as "earnings: unknown."
     - If the live price difference is negligible or does not alter the technical picture, omit the `PREMARKET NOTE:` line.
   - **CRITICAL:** This live price is **CONTEXT ONLY**. The verdict (`CLOSE` / `RECOMMEND EXIT` / `WATCH` / `HOLD`) is still computed entirely from the SETTLED read per steps 2–3, unchanged. This step NEVER changes, overrides, or suppresses a verdict, only annotates it — do not let this step's existence create any ambiguity about which price is authoritative for classification.

5. **Earnings timing check (token economy — non-CLOSE positions only):**
   - Run this check ONLY for positions that did NOT already trigger a hard CLOSE
     in steps 2–3 — i.e. skip it if ANY of: `thesis_invalidated: true`,
     `pct_max_profit_captured >= 0.80`, `DTE < 0` (already expired — unconditional
     CLOSE regardless of profit/loss, see step 6), OR (`0 <= DTE <= 7` AND NOT
     underwater). A position already hard-CLOSEd doesn't need an earnings read.
   - Run one `WebSearch` for the ticker's next confirmed earnings date.
   - Compare the next confirmed earnings date against the position's expiration date.
   - If the next confirmed earnings date falls BEFORE the position's expiration date AND the underlying's close is within 5% of the short strike (`close <= short_strike * 1.05`): flag `EARNINGS_RISK`.
   - If the earnings date is not confirmable: note "earnings: unknown — verify manually" (do NOT treat unknown as a trigger, and do NOT treat unknown as clear either).

6. **Classify position verdict:**
   **Design principle — judgment may escalate, never suppress.** Hard-CLOSE triggers are deterministic and must never be downgraded, overridden, or suppressed by any judgment check. RECOMMEND EXIT is an escalation tier evaluated when no hard-CLOSE trigger fired, or to surface genuine judgment calls.

   - 🔴 **CLOSE (hard, unconditional, deterministic):**
     - `thesis_invalidated` is true (short strike breached: `close < short_strike` — this is the ONLY condition that sets `thesis_invalidated` as of 2026-09-05; MA150 breach alone does not hard-close, see the `MA150_BREACH` RECOMMEND EXIT tier below), OR
     - `pct_max_profit_captured` is KNOWN (not `unknown`, see step 3) AND `>= 0.80` (80% profit target reached — buy back at 20% of credit; default baseline GTC target), OR
     - `DTE < 0` (already past expiration — settlement/assignment is happening or has happened; there is no "wait for reversal" option on an expired contract, this closes REGARDLESS of profit/loss, including when `pct_max_profit_captured` is unknown). Reason: "Time stop: DTE < 0, already past expiration — resolve immediately". OR
     - `pct_max_profit_captured` is KNOWN AND `0 <= DTE <= 7` AND the position is NOT underwater (`pct_max_profit_captured >= 0` — breakeven or any profit level counts as not underwater here, even if below the 80% target). Reason: "Time stop: DTE <= 7 with profit captured / not underwater".
     - **Annotate, never suppress on thesis invalidation:** When `thesis_invalidated` fires (strike breach), check `checks.volume_confirmed_breakdown`. If false (breach occurred on below-average volume), the verdict is STILL CLOSE (hard trigger is never weakened) — but append `(light volume — possible whipsaw, verify manually)` to the reason. If volume confirmed the breakdown, no annotation needed, or optionally note `(volume-confirmed breakdown)`.

   - 🟠 **RECOMMEND EXIT (judgment/escalation layer — always with named reason code and one-line justification; NEVER forces CLOSE label; always evaluated even when no CLOSE trigger fired):**
     - `STRIKE_UNKNOWN` (fail-safe, checked first): `checks.short_strike_unknown` is true (the `short_strike` input was missing/null, so `thesis_invalidated` could not be evaluated — a `false` there means "not measured," not "confirmed intact"). Reason format: `STRIKE_UNKNOWN: short_strike was not provided — thesis could not be evaluated, risk is unmeasured. Verify manually.` This overrides WATCH/HOLD for this position regardless of any other check's result; it does NOT override a CLOSE trigger above, since those don't depend on `short_strike` being known (time-stop, profit-target) except the strike-breach CLOSE itself, which is also unmeasured in this state — treat as RECOMMEND EXIT, not CLOSE, since a breach can't be confirmed either.
     - `PROFIT_UNKNOWN` (fail-safe, same treatment as `STRIKE_UNKNOWN`): `pct_max_profit_captured` is `unknown` per step 3 — either the entry-credit field was ambiguous, or either leg's current close-price lacked usable (non-stale) bid/ask. Reason format: `PROFIT_UNKNOWN: entry credit or current close pricing could not be read reliably ([which field(s)/leg(s) and why — ambiguous entry-credit field, or missing/stale bid-ask on a leg]) — profit/underwater state is unmeasured. Verify manually.` Overrides WATCH/HOLD; does NOT override the `thesis_invalidated`/`DTE < 0` CLOSE triggers above (neither depends on `pct_max_profit_captured`), but DOES suppress the two profit-dependent CLOSE triggers (80%-target, not-underwater time-stop) and the `TIME_RISK` tier below — none of those can be evaluated without a reliable entry credit, so none fire; if `STRIKE_UNKNOWN` also applies to the same position, both reason codes appear (position is doubly unmeasured).
     - `MA150_BREACH` (locked advisory-only 2026-09-05, final config): `checks.broke_ma150_support` is true AND `thesis_invalidated` is false (short strike not yet breached — if it also breached, that's already the hard CLOSE above, this tier doesn't double-fire). Reason format: `MA150_BREACH: settled close ($<close>) below 150-day MA ($<ma150>), short strike ($<short_strike>) not yet breached. Advisory, not a hard stop — a $3k Global-Heap-Allocator backtest paired MA150-as-a-hard-stop against the final loosened-candle entry rule (any green close, not strict hammer/engulfing) and found it catastrophic ($116.21/mo strike-only vs -$19.57/mo with MA150 hard stop): looser entries land closer to MA150 at signal time, so a hard MA150 stop whipsaws out of positions that still have room to work. Human judgment call.`
     - `EARNINGS_RISK`: The position's next confirmed earnings date falls before its expiration date AND the underlying's close is within 5% of the short strike (`close <= short_strike * 1.05`). Reason format: `EARNINGS_RISK: earnings on <date> before expiry <exp_date> with close ($<close>) within 5% of short strike ($<short_strike>)`. If earnings date is unknown, do not trigger `EARNINGS_RISK`; note "earnings: unknown — verify manually".
     - `TIME_RISK`: `pct_max_profit_captured` is KNOWN AND `0 <= DTE <= 7` (not negative — an expired position is already a hard CLOSE above, this tier never applies to it) AND the position IS underwater (`pct_max_profit_captured < 0`) AND `thesis_invalidated` is false (thesis still intact). Reason format: `TIME_RISK: DTE=<n> <= 7 and underwater (captured=<pct>%), but thesis intact. Defined max loss is $<max_loss_per_share> ($<total_max_loss> total, capped). Holding into final week is a deliberate bet on reversal, not blind hope.`

   - 🟡 **WATCH (unchanged):**
     - `thesis_invalidated` is false, no RECOMMEND EXIT trigger, but `rsi_overbought` is true (RSI > 70) OR `bearish_candle` is true (`shooting_star` or `bearish_engulfing`) — discretionary reversal signal, does not force a close.

   - 🟢 **HOLD:**
     - None of the above (thesis intact, `short_strike_unknown` is false, profit < 80%, DTE > 7, no earnings risk, momentum/candles intact).

## Output
Keep it short and scannable — this goes straight to Telegram, not a report file.
If step 1's early-assignment check produced any `EARLY_ASSIGNMENT_DETECTED:` line(s), they come
FIRST, each on its own line, before everything below — the wrapper scans for
this marker to trigger a separate, immediate high-priority alert.
Format:

```
Bull Put Spread Exit Guard — <date>
<N> open position(s) found.

[one line per position, followed by optional PREMARKET NOTE line]
[if any unpaired/ambiguous legs were found in step 1 alongside valid pairs,
 list them here in the same format as the zero-pairs case above:
   [TICKER] [side] [strike] [expiry] qty=[n] — [why it didn't pair]]
```

Line format for each position:
`[Ticker] [short_strike]/[long_strike] exp=[date] DTE=[n] | captured=[pct]% | verdict=[CLOSE/RECOMMEND EXIT/WATCH/HOLD] | reason=[why, including any reason code and the light-volume annotation when applicable]`
(`[pct]` = `pct_max_profit_captured * 100`, e.g. a ratio of 0.35 displays as "35", not "0.35" — the underlying ratio is still what all threshold comparisons above use. If `pct_max_profit_captured` is `unknown` per step 3, display `captured=unknown` instead of a number.)

If a premarket note applies (meaningful move vs strike/MA150 or data unavailable), place it on its own line directly after that position's main verdict line, before moving to the next position:
`  PREMARKET NOTE: [settled close, live price, and movement vs strike/MA150, or "premarket price: unavailable — verify manually"]`

Then, on its own two final lines, emit exactly:
UNPAIRED_LEGS: <N>
POSITIONS_CHECKED: <N>
(`UNPAIRED_LEGS` is the count of unpaired/ambiguous legs found in step 1 —
0 if none — always emitted, even when every leg paired cleanly.)

**`POSITIONS_CHECKED` must be the literal last line of the entire response — nothing may follow it,
not even a trailing blank line with content after, a "trade math for reference" recap,
or any other addendum.** The wrapper script parses the last non-empty line and hard-fails
the run (no alert delivered) if it doesn't match `^POSITIONS_CHECKED: [0-9]+$` exactly —
any text after this line, however small, breaks delivery of the whole report.

Do not add commentary, recommendations, or risk assessment beyond the verdict, one-line reason, and factual premarket note — this is a factual listing only. The human decides what action to take.

