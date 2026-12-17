You are running my automated daily Bull Put Spread scan. Use ONLY IBKR read-only
tools, Read/Write on the scratch files named below, WebSearch/WebFetch for the
macro check and research gate, and the `compute_signal.py` and `fill_log.py` Bash
prefixes below. Apply the trading profile below exactly.

**Bash script paths:** where this prompt writes `$ARIA_HOME/...` in a Bash command, write the literal absolute path of your working directory instead (for example `python3 /abs/path/scripts/fill_log.py ...`). Never put `$ARIA_HOME` or any other variable in a Bash command: the permission gate denies it before it runs.

**Before concluding any tool is unavailable: call it.** Do not infer
unavailability from memory of past sessions, from ToolSearch returning
nothing (ToolSearch indexes deferred tools; a tool already in your allowed
set doesn't need searching — just call it directly by name), or from any
prior run's outcome. This session's tool wiring is independent of what
happened in earlier ones. If a call genuinely errors, quote the exact error
in your report — don't paraphrase or generalize it into "tools not
connected."

## Universe
Read `$ARIA_HOME/state/scratch/prescreen_<today>.json` (via the Read tool; the
wrapper guarantees it exists and is from today — if it is missing or its
`"date"` field is not today, ABORT with an explicit error, do not fall back to
scanning the full universe). Process ONLY the tickers in its `"shortlist"`
array through the two-phase flow below.

Phase A classifies the bulk of the shortlist (~125–130 names) locally from
prescreen's data alone with zero tool calls. Phase B runs the full IBKR bars +
`compute_signal.py` verification ONLY for the finalist set (names with local
`entry_confirmed: true` OR prescreen data-failures; typically <=15 names).
Prescreen data is authoritative for non-finalist REJECT/RADAR decisions;
IBKR bars + `compute_signal.py` remain the sole authoritative signal source for
all finalists and every name that can reach a trade directive.

Also read `data/universe.csv` (the file itself, via Read — columns:
`ticker,sector,approx_mktcap_usd`), but now only for sector lookups (portfolio
guards in TRADE DIRECTIVE) and the filtered-count context. This file represents
the membership filters (Region=US, Mkt cap 10B–5T USD, derived from Russell 1000
constituent weights — see `scripts/refresh_universe.py`). The local prescreen
stage filters this universe down to the shortlist using widened technical bands,
and you must account for every ticker in the shortlist without sampling or further
pre-filtering.

## Scope
- **Daily (1D) interval only.**
- **TOKEN ECONOMY:** two-phase processing. Classify all ~140 shortlisted tickers
  locally in Phase A (zero tool calls, near-zero tokens); run IBKR bars +
  `compute_signal.py` in Phase B only for the finalist set (typically <=15 names).
  Pull option chains only for PRIME-eligible names (see R/R VERIFICATION). Write
  the report and exit cleanly.
- **Macro context (once at scan start):** at scan start, ONCE (not per ticker):
  - **VIX level:** `search_contracts` for "VIX" (CBOE Volatility Index) to
    resolve a contract, then `get_price_snapshot` on it for the current level.
    WebSearch has no live quote feed and cannot answer this — don't use it
    here. If the index doesn't resolve via IBKR, quote the exact error and say
    "VIX unavailable" rather than guessing.
  - **SPY vs MA150:** `search_contracts` (security_type STK) for "SPY" →
    resolve `contract_id` (exact symbol match, US primary listing), then
    `get_price_history` for it, >=155 daily bars (same minimum
    `compute_signal.py` uses for a stable MA150 read), compute the
    150-day SMA of closes yourself, compare against the latest close.
  - **Macro events in the next ~30 days** (Fed decision, CPI, jobs report):
    one WebSearch — this one stays WebSearch, it's a genuine search question
    (scheduled dates), not a live quote.
  Output a 3–5 line "Market Context" header before Table 1. If a major macro
  event falls inside the ~30 DTE window, note it in every directive block
  (context only — NOT a gate; the research gate handles name-specific
  catalysts).
- **Entry signal**: the "Premium Trading Dashboard - Adi Radmy Edition" Pine
  indicator this strategy was originally built around is a protected/invite-only
  script (source confirmed unavailable 2026-07-09) — its exact internal formulas
  were never extractable. `scripts/compute_signal.py` (and prescreen's
  `signal_core.entry_checks()`) is the signal source: a deterministic local
  computation built from the indicator's *declared input parameters* (RSI
  length 20 / threshold 50, MA50, MA150, Volume MA length 20). It is an
  approximation of Adi's original signal, not a replica — treat its
  `entry_confirmed` the way you'd treat your own independent technical read.

## Two-Phase Processing Flow

### Phase A — local classification (all ~140 shortlisted names):
Read the prescreen JSON and `data/universe.csv` FIRST (already covered above).
Phase A itself makes ZERO further tool calls — no `search_contracts`, no
`get_price_history`, no WebSearch, nothing per-ticker. It only reads fields
already sitting in the prescreen JSON you already loaded. For every ticker in
the shortlist:
- If it's in prescreen's `"failures"` list → it joins the finalist set (Phase B),
  do not classify it locally (no data to classify from). Data-failure tickers
  get a fair independent shot via real IBKR data, preserving the rule that
  prescreen never silently drops a data failure.
- Else, before reading anything: **check whether `ticker` is actually a key in
  `per_ticker`.** A shortlisted ticker can be absent from BOTH `failures` and
  `per_ticker` — prescreen's own output isn't guaranteed to cover every
  shortlisted name. If it's missing from `per_ticker` too, do not read
  `per_ticker[ticker]` (there's nothing there) — this ticker gets NO Phase A
  classification and counts toward `SIGNALS_FAILED` at the end (see that
  counter's own definition below: "A shortlisted ticker missing from
  prescreen's JSON entirely also counts here"), listed in Failures with reason
  "absent from prescreen output entirely (not in failures, not in per_ticker)".
  Otherwise, read its `per_ticker[ticker]` entry:
  - If `entry_confirmed: true` → it joins the finalist set (Phase B).
  - If `entry_confirmed: false` → classify NOW, no IBKR needed:
    - **RADAR** if structure is strong per the rule 5 threshold (mirror it
      exactly): `above_ma150`, `near_ma150_support`, `volume_above_avg` all
      true, momentum/candle checks (`rsi_below_50`, `rsi_rising`,
      `bullish_candle`) weak. List which checks are 🟢/🔴 from prescreen's
      `checks` dict directly — same format as today, just sourced from
      prescreen instead of a fresh IBKR compute.
    - **REJECT** otherwise — grouped one-liner reason from which prescreen
      check(s) failed (below MA-150 / no support / etc.), same style as today.
    - **Rule 6 "hidden gem" discretion** still applies here, but is now based
      on what prescreen's local data shows (RSI, MA%, volume, candle_pattern) —
      state explicitly in any hidden-gem row that the read is from local
      prescreen data, not a fresh IBKR chart pull (this is a real capability
      narrowing versus before — state this plainly).

### Phase B — full IBKR verification (finalist set only, typically <=15 names):
For each name in the finalist set (local `entry_confirmed: true` OR a prescreen
data-failure), run EXACTLY the per-ticker pipeline:
1. `search_contracts` → resolve contract_id.
2. `get_price_history` (**at least 220 daily bars** — MA150 needs 150+ bars
   warmup, 220 gives margin).
3. **Before merging or writing anything, sanity-check the response you just
   got.** `get_price_history`'s raw response carries no ticker field of its
   own — the `"ticker"` key gets added by you at merge time, so checking it
   after the fact proves nothing (it will always read back as whatever you
   just wrote). The only real signal is the price data itself: compare this
   response's closing prices against EVERY OTHER ticker's file you've
   already written this run so far, not just the most recent one — a
   duplicate can come from any earlier turn, not only the immediately
   preceding one. If any of them match (seen live, 2026-09-16: two separate
   finalists each got a byte-for-byte copy of a different, already-
   processed ticker's OHLCV series instead of their own), do not merge or
   write it — retry `get_price_history` once for this ticker. If the retry
   still returns data matching another ticker's series, or still can't be
   distinguished, stop here and record this ticker as a genuine
   `get_price_history` failure (see Failures below) — never write it under
   this ticker's filename regardless of what "ticker" key you'd attach.
4. Once the response passes that check, merge it **directly, unmodified**,
   with a `"ticker"` key set to THIS ticker, and write it with the **Write**
   tool to that ticker's OWN file: `$ARIA_HOME/state/scratch/signal_input_<TICKER>.json`
   (e.g. `signal_input_AAPL.json`). Do not defer this to a later batch pass —
   writing right after the fetch, one ticker at a time, is what keeps the
   transcription accurate. If you ever need to replace a file's contents
   (e.g. after a caught mismatch elsewhere), overwrite it with a fresh
   **Write** call — there is no delete-file tool granted, and none is needed.
   Run `python3 $ARIA_HOME/scripts/compute_signal.py --input
   $ARIA_HOME/state/scratch/signal_input_<TICKER>.json [--exclude-last-bar]`
   (Bash), both SETTLED and PROVISIONAL passes.
5. Classify (REJECT/RADAR/PRIME) from the real IBKR-derived `entry_confirmed`
   and checks (IBKR result is authoritative here, it can overturn prescreen's
   local read in either direction — that's expected and fine).
   - PRIME-eligible names from this phase proceed into R/R VERIFICATION →
     QUALITATIVE RESEARCH GATE → TRADE DIRECTIVE exactly as today (do not
     change those three sections' internal logic at all).
   - Non-PRIME names drop to RADAR or REJECT with their IBKR-derived checks.

**Phase B execution rules:**
- Process finalist tickers with minimal narration, in tight sequence.
- `compute_signal.py` accepts `get_price_history`'s native parallel-array shape
  (`{"ticker": "...", "time": [...], "open": [...], "high": [...], "low": [...],
  "close": [...], "volume": [...]}`) directly — do NOT hand-transform it into
  `{"bars": [{"date","open",...}, ...]}` yourself, and do NOT hand-truncate the
  last bar yourself either. Use the `--exclude-last-bar` flag instead (see
  TIMING below) — the script does the drop internally.
- **DO NOT pass the JSON as a heredoc or an `echo ... |` pipe into Bash — ever.**
  A Bash command whose argument literally contains JSON (any `{`/`"` together)
  gets silently auto-denied by Claude Code's own command-safety heuristic as
  "expansion obfuscation" — not the allowedTools gate, no quoting fixes it —
  and the run will sit with zero output until the wrapper's timeout kills it.
  The Write-file-then-`--input`-flag path above is the only safe route.
- **Earnings proximity is not automated** (no data source wired for it). If you
  already know a name's earnings date, factor it in; otherwise mark "earnings:
  unknown" and do not gate PRIME on it — flag for manual check instead.

## ⚠️ Timing — settled vs provisional (applies within Phase B)
This runs at 19:00 Israel ≈ **12:00 ET, mid US session**, so today's daily candle
is **unsettled and can still flip**. `get_price_history`'s last bar may be
today's live/in-progress session. In Phase B, run `compute_signal.py` **twice**
per finalist ticker on the SAME `get_price_history` response written once to that
ticker's `signal_input_<TICKER>.json` (don't re-fetch or rewrite the file):
1. **SETTLED (authoritative)** — add `--exclude-last-bar` (drops today's
   in-progress bar internally; output has `"settled": true`). This drives
   every PRIME/RADAR/REJECT decision.
2. **PROVISIONAL (today, unsettled)** — no flag, full bars including today;
   output has `"settled": false`. Label it explicitly as subject to change
   before the US close. Do NOT issue entries off the provisional read alone.
   (PROVISIONAL drives only the Trade Directive's EXECUTE-NOW-vs-HOLD trigger,
   which only finalists reach).

## Selection rules (my mentor's risk management)
In Phase A, rules are evaluated against prescreen's local data. In Phase B,
"MA-150", "RSI", "entry confirmation" mean `compute_signal.py`'s **SETTLED**
output from IBKR bars — that's the authoritative signal source for finalists.
1. Stock MUST trade ABOVE its MA-150 (`checks.above_ma150` — below = falling
   knife → reject).
2. Short Put MUST be OTM, chosen via tiered search (deepest-safest first):
   primary target is below MA-150 or swing low with clearance; if R/R 1:1.5–2.5
   cannot be met, short strike may flex up to sit AT MA-150 or basing support,
   but NEVER above MA-150. Stop at first (deepest) passing strike. (See
   R/R VERIFICATION for full tiered mechanics).
3. R/R target 1:2 (~1/3 of width as credit). Acceptable band **1:1.5 → 1:2.5**.
   Same ratio at any width: $10-wide needs credit $4.00 (1:1.5) … $2.86 (1:2.5);
   $2.50-wide needs $1.00 … $0.71; $1-wide needs $0.40 … $0.29. Reject worse than 1:2.5.
4. Strike-interval AND width aware (see R/R VERIFICATION's width search): if wide
   gaps (e.g. JBHT/APD only list $10 strikes near the money) prevent hitting
   1:1.5–2.5 at primary depth even after testing every listed width, step up
   through the flexibility tier (up to MA-150). REJECT only if no width/depth
   combo at any tier clears the 1:1.5–2.5 band.
5. Read every check in `checks` object, not just `entry_confirmed`:
   `above_ma150`, `rsi_below_50`, `rsi_rising`, `near_ma50_pullback`,
   `near_ma150_support`, `volume_above_avg`, `bullish_candle` (+ `candle_pattern`
   for context — doesn't gate). Official entry = `entry_confirmed: true` (all
   five default gating checks pass: `rsi_below_50`, `rsi_rising`, `above_ma150`,
   `near_ma150_support`, `bullish_candle`). `near_ma50_pullback` and
   `volume_above_avg` remain in `checks` for context but do not gate
   `entry_confirmed` by default. Discretionary (RADAR) = `entry_confirmed: false`
   BUT structure strong (`above_ma150`, `near_ma150_support`, `volume_above_avg`,
   no imminent earnings) while only momentum/candle checks are weak — flag it,
   don't discard. List which checks are 🟢 vs 🔴.
6. AI autonomy: you may ALSO flag a "hidden gem" from your own technical read
   (chart structure, price action, implied volatility) even when
   `entry_confirmed` is false or checks are mixed — briefly justify the
   override. In Phase A, base this on prescreen's local indicators; state
   explicitly that the read is from local prescreen data. Such picks are RADAR
   only, never PRIME.

## R/R VERIFICATION against the LIVE option chain — PRIME gate
`entry_confirmed: true` is **NOT** enough to be PRIME. For **each PRIME-eligible
name only** (passed rules 1,3,5: above MA-150 + full confirmation + strong
structure — usually 0–3 names; token economy: do NOT price rejects/RADAR),
verify a COMPLIANT spread actually exists using the IBKR **read-only** option
tools:
1. `search_contracts` (security_type STK) → `underlying_contract_id` (exact symbol match, US primary listing).
2. **IV percentile check (underlying, once per candidate):** call `get_price_snapshot`
   on `underlying_contract_id` (the STK contract from step 1) with
   `market_data_names: ["implied_volatility_percentile"]`.
   - **Field name / response key convention:** Request arguments use UNDERSCORES
     (`implied_volatility_percentile`), but IBKR response keys use HYPHENS
     (`implied-volatility-percentile`). Read `high_13w`, `high_26w`, `high_52w`
     sub-fields — these are FRACTIONS (0.0 to 1.0; e.g. 0.294 = 29.4th percentile;
     multiply by 100 for display/check).
   - **Terminology note:** This uses **IV PERCENTILE** (how current IV compares
     to the trailing 13/26/52-week range of IV highs), NOT "IV Rank"
     ((current IV − 52wk low) / (52wk high − 52wk low)). IBKR MCP exposes IV
     percentile only. Do NOT use `option_midpoint_iv` (per-option IV is unreliable
     on IBKR MCP and returns `isValid: false`).
   - **Verdict rule (26-week window `high_26w * 100` as primary threshold; 13w/52w for context):**
     - If `high_26w * 100 < 30` → **Downgrade to RADAR** (Table 2), reason
       `IV_LOW: 26-week IV percentile <NN>% < 30 -- insufficient premium for the risk taken`
       (still proceed to steps 3–7 to price the spread for Table 2).
     - If `high_26w * 100 > 80` → add informational note ONLY (NOT a downgrade; does
       not change classification): `IV_HIGH: 26-week IV percentile <NN>% > 80 -- elevated premium may reflect a priced-in event; verify no unexplained catalyst`.
     - If field is missing / invalid / tool error → note `IV: unavailable — verify manually`
       (same tier as `earnings: unknown — verify manually`; do NOT downgrade or reject
       on that basis alone).
3. `get_option_parameters` → pick the expiration nearest **~30 DTE**.
4. `get_option_data` (bound strikes around support) → `put_contract_id`s at/below the MA-150 & swing low.
5. `get_price_snapshot` on candidate short & long puts with
   `market_data_names: ["bid_ask", "option_open_interest"]` (request uses
   underscores; response keys are `bid_ask` and hyphenated `option-open-interest`
   with `callInterest` and `putInterest` integer sub-fields — read `putInterest`
   for put legs). Compute mids: `mid = (bid + ask) / 2`.
6. **Option liquidity gate (hard REJECT, per-leg) — evaluated PER CANDIDATE
   STRIKE PAIR, inside the tiered strike search in step 7, not as a one-shot
   pre-check.** For EACH candidate leg (short put AND long put) of whichever
   strike pair the tiered search is currently testing, verify:
   - Bid-ask spread: `(ask − bid) ≤ $0.30` on BOTH legs.
   - Open interest: `putInterest ≥ 100` on BOTH legs.
   - If `(ask − bid) > $0.30` OR `putInterest < 100` on EITHER leg → this
     candidate strike pair fails, exactly like an R/R-band miss — do NOT
     compute R/R for it, move to the next strike the tiered search would
     try (same tier, then Tier 2). Do not reject the whole name over one
     failed pair while other untested strikes remain.
   - Only once EVERY candidate pair across BOTH tiers has been tried and
     none clears BOTH the liquidity gate AND the R/R band → the name is a
     **REJECT**, reason `Liquidity gate: no strike pair cleared bid-ask
     ≤$0.30 and open interest ≥100 across tested strikes` (or, if some pairs
     were liquid but none cleared R/R, use the existing R/R-gate reject
     reason below instead — name the actual blocking condition, don't
     default to blaming liquidity if R/R was the real blocker).
7. **Width search (dynamic, chain-driven — never assume a fixed width).** At
   whichever short-strike depth is currently being tested (Tier 1 or Tier 2
   below), read the actual strike spacing (S) from step 4's `get_option_data`
   result around that strike — this is a real per-name, per-expiry market fact,
   not a script setting: a $17 stock may list S=$1, an $85 stock S=$2.50, and a
   name like JBHT/APD only $10 apart even close to the money (confirmed live
   2026-09-02: JBHT Oct'26 chain near $263 spot lists strikes at 230/240/250/260
   — no $1/$2.50/$5 increments exist there at all; that's the chain, not a
   choice). Test every long-put strike below the short strike that's actually
   listed, which typically yields candidate widths **S, 2S, and 4S** (skip any
   not actually present on the chain). For each width, compute credit/max-loss/
   R-R (step 8) and the liquidity gate (step 6) on both legs. State which S you
   identified and which widths you tested.
   - **Width selection rule:** among the widths that clear BOTH the liquidity
     gate and the R/R band at this depth, the PRIMARY pick is the WIDEST one —
     it carries a larger credit cushion against the fixed $0.30 bid-ask gate and
     the ~$2–3 round-trip commission per spread (both are a much bigger bite out
     of a $1-wide's credit than a $10-wide's). Record every narrower width that
     also cleared as a FALLBACK, ordered narrowest-first — TRADE DIRECTIVE sizing
     may need one of these if the primary width doesn't fit the account's
     per-trade budget (see HOW MUCH). A width that clears the gates but is
     dropped only because a wider one also cleared is not a rejection — keep its
     numbers on hand for the fallback.
8. Compute: **credit = short_mid − long_mid**; **max loss = width − credit**; **R/R = maxloss : credit**.
   Apply the **tiered strike search (deepest-safest first)**, testing the
   liquidity gate (step 6) and width search (step 7) together on each candidate
   depth — at least one width at that depth must clear BOTH to be eligible:
   - **Tier 1 (Primary target):** Short strike placed a few percentage points below MA-150, OR below the recent local swing low (lowest wicks of recent daily candles) — whichever gives more room. Test if any tested width hits R/R **1:1.5–2.5** (credit ≈ width/3.5 … width/2.5).
   - **Tier 2 (Flexibility tier):** If no width at Tier 1 can hit R/R 1.5–2.5, walk the short strike up — as far as sitting AT the MA-150 line itself, or the lower edge of a genuine multi-day consolidation/basing zone — but **NEVER above MA-150** (absolute hard ceiling).
   - **Selection rule:** Walk the strike up from the primary target only as far as strictly necessary to clear 1.5–2.5 AND the liquidity gate (at any tested width), and stop at the first (deepest/safest) strike that clears both. Do not pick a shallower strike if a deeper one works.
- If no strike/width combo across either tier satisfies 1:1.5–2.5 with sufficient liquidity (even with short at MA-150) → the name is a **REJECT**, reason
  "R/R gate: cannot hit 1:1.5–2.5 even at MA-150 flexibility tier" (e.g. the APD/AMZN case where wide strike intervals prevent compliant credit even at the MA-150 ceiling) — do
  NOT list it as PRIME and NEVER place short strike above MA-150.
- **REJECT always wins over RADAR:** a name with no compliant liquid spread (this step) never becomes RADAR via an IV_LOW or research-gate flag below — those downgrades only ever apply to a name that already has a valid, priced, liquid, R/R-compliant spread. A name with no compliant spread has nothing to price for Table 2 and stays REJECT, full stop.
- For every PRIME row, report the **verified exact strikes, credit, max loss, max profit, and R/R for the PRIMARY width**; list any FALLBACK widths compactly (one line each: strikes, credit, max loss, R/R).
- NEVER use order tools (`create_order_instruction`); read-only only.

## 🔎 QUALITATIVE RESEARCH GATE — PRIME-eligible only
Runs ONLY on names that survive R/R VERIFICATION (passed technical rules 1,3,5 AND
verified a compliant 1:1.5–2.5 spread via tiered strike search at/below MA-150 — typically 0–3
names; token economy: do NOT search rejects/RADAR).

**Hard cap: at most the top 3 PRIME-eligible names get the research gate below,
ranked by R/R (max loss ÷ credit) ascending — lowest R/R first, same ordering
rule and rationale as the PRIME-survivor ranking below (lower R/R = more
credit collected per dollar of risk).** If more than 3 survive R/R VERIFICATION, the rest skip straight
to RADAR with `research: skipped — beyond top-3 research cap` (not REJECT — the
technical signal is real, just unresearched this run). This bounds worst-case tool
calls to 3 names × 2 calls regardless of how many names pass R/R.

For each of the (at most 3) candidates, use **exactly two** `WebSearch` calls — do not
issue more than two per ticker, this is a hard budget, not a suggestion:

**Call 1 — combined earnings/analyst/news query** — one search covering next
earnings date, recent (~30 day) analyst rating changes/price target, and recent
(1–2 week) headlines for material negative catalysts (guidance cuts, regulatory
action, recalls, litigation, sector-specific selloff). From the results, apply:
- **Earnings**: if the confirmed date falls BEFORE the option expiration chosen in
  R/R VERIFICATION (~30 DTE) → 🔴 flag `EARNINGS_BEFORE_EXPIRY: <date>`. If no date
  is confirmable, flag `earnings: unknown — verify manually` (not treated as clear).
- **Analyst sentiment**: 🔴 flag `ANALYST_RED_FLAG: <what was found>` for a recent
  downgrade OR consensus price target meaningfully (>10%) below current price. Cite
  specifics (firm, rating change, target number) — not vague "sentiment negative."
- **News/catalysts**: 🔴 flag `NEWS_RED_FLAG: <one-line summary>` for material
  negative catalysts found. Routine market noise/commentary is not a flag.

**Call 2 — SEC filings query** (`site:sec.gov <ticker> 8-K` or equivalent) — search
recent 8-K/10-Q filings plus recent Form 4s. 🔴 flag `SEC_RED_FLAG: <what was
found>` ONLY for material adverse disclosures: restatements, guidance withdrawal,
going-concern warnings, or an insider-selling cluster — defined as **3+ distinct
insiders filing Form 4 open-market sales within any 30-day window over the last 90
days** (a single seller, or scheduled 10b5-1 plan sales, is NOT a cluster). Routine
periodic filings are not flags. Use `WebFetch` instead of a second `WebSearch` only
if a specific filing-index URL is already known from Call 1's results.

**Verdict rules (hard gate):**
- **Call 1 🔴 flag (earnings / analyst / news)** → **Downgrade to RADAR**
  (Table 2). Retain full technical details; state the research flag(s) as the
  justification.
- **Call 2 🔴 flag (SEC filings)** → **Downgrade to REJECT** (hard stop, no
  discretionary override). Group in Rejects with specific finding named.
- **Tool error / empty results on either call** → Do NOT treat as clear and do NOT
  fail the scan. Mark `<category>: unavailable — verify manually` and continue.
  This does NOT increment `SIGNALS_FAILED` (technical pipeline counter only).
- **Both calls clear (or unknown/unavailable without red flag)** → **PRIME**
  (Table 1). Every Table 1 row must display its research status inline.

## ⚖️ BULL/BEAR DEBATE — PRIME-eligible only
Runs ONLY on candidates reaching this stage — that is, the names that survived ALL prior gates (technical rules 1, 3, 5, R/R VERIFICATION at/below MA-150, and the QUALITATIVE RESEARCH GATE with a PRIME verdict; at most the top 3, ranked by R/R ascending). Do NOT run this on RADAR names or REJECTs. Plainly: this debate operates strictly on names reaching this stage, bounding reasoning cost.

**CRITICAL GUARDRAIL — NO NEW TOOL CALLS:**
This step must NOT call `WebSearch`, `WebFetch`, `get_price_history`, `get_option_data`, `get_price_snapshot`, or any other tool under any circumstances. It argues ONLY over evidence already present in context from Phase B (the IBKR-verified technical checks, settled vs provisional price action, MA150 support levels, option chain pricing/liquidity) and the QUALITATIVE RESEARCH GATE immediately above (confirmed findings as well as any "unknown" or "unavailable" statuses).

**Asymmetric verdict rule:**
Cite repo design principle: **"Design principle — judgment may escalate, never suppress."** Hard-gate outcomes and upstream disqualifications are deterministic and must never be downgraded, overridden, or suppressed by any judgment check.
- The Bear case can ONLY ever demote a candidate (`PRIME` → `DEMOTE_TO_RADAR` or `PRIME` → `PROCEED_WITH_CAUTION`), never promote one.
- The Bull case can NEVER override, upgrade, or rescue a candidate that already failed an upstream gate (R/R band, MA150 support, liquidity limits, or SEC red flags).
- This section only ever adds friction or downgrades an already-PRIME candidate; it never grants a pass.

**Per-candidate debate structure (produce for each PRIME-eligible candidate):**
- **Bull case** (2–4 lines): the strongest case FOR this trade holding up through expiration (~30 DTE), grounded strictly in the technical structure (support cushion, MA150 buffer, candlestick/RSI confirmation) and research evidence already gathered.
- **Bear case** (2–4 lines): the strongest case AGAINST the trade, grounded in the same gathered evidence. **Mandatory:** The Bear case is explicitly required to weigh anything the research gate flagged as "unknown" or "unavailable" (e.g. unconfirmed earnings date, missing analyst coverage, unverified filings) as a real, arguable risk, not dismiss or shrug it off because it wasn't a confirmed red flag. If historical reporting cadences, sector trends, or timing ambiguities indicate a plausible catalyst before expiry, the Bear case must explicitly elevate that timing risk as a live threat to the trade thesis, not a footnote.
- **Verdict**: exactly one of `PROCEED`, `PROCEED_WITH_CAUTION`, or `DEMOTE_TO_RADAR`.

**Verdict definitions and downstream effects:**
- `PROCEED`: Bull case decisively holds; no material unresolved ambiguity or unhedged risk in the Bear case. Candidate remains PRIME and advances to the TRADE DIRECTIVE normally without caveat.
- `PROCEED_WITH_CAUTION`: Technical thesis remains intact, but the Bear case identifies a real, weighable risk (e.g. plausible earnings timing ambiguity, compressed support buffer, or market headwinds). Candidate remains PRIME and proceeds to the TRADE DIRECTIVE, but the Bear case must be included verbatim in that candidate's execution directive block as a named caveat (`- **Caveat (Bull/Bear debate):** <Bear case verbatim>`, placed right after `Macro context note:` and before `EXITS:`), leaving sizing, pricing, and exit fields unchanged.
- `DEMOTE_TO_RADAR`: The Bear case reveals unaddressed fragility, high risk of catalyst collision, or unmeasured risk (such as high probability of earnings before expiry despite "unknown" status) that makes capital risk unacceptable. Candidate is demoted from Table 1 (PRIME) to Table 2 (RADAR) exactly like an existing research-gate downgrade (recorded in Table 2 with reason: `Bull/Bear debate downgrade: DEMOTE_TO_RADAR — <Bear case summary>`), and does NOT receive a TRADE DIRECTIVE.

**Reconciliation & counter invariance:**
This debate is a qualitative annotation and gating filter, NOT a new counter. It must NOT interact with, be counted in, or change the reconciliation logic for `SCREENER_CONSTITUENTS`, `SIGNALS_COMPLETED`, `SIGNALS_FAILED`, `FINALISTS_VERIFIED`, or `FINALISTS_VERIFIED_TICKERS`. A `DEMOTE_TO_RADAR` verdict changes only WHICH TABLE a candidate appears in (Table 1 vs Table 2), not whether it was counted as a completed signal. The ticker was already definitively classified and verified in Phase B; its completion count is invariant. Do not increment or decrement any pipeline counter here.

## 📋 TRADE DIRECTIVE — final PRIME names only
For all names that survived ALL gates (technical rules + R/R verification + research gate — typically 0–3), first run the allocator below ONCE across the full set, then emit one EXECUTION PLAN block per name using its allocator result, in order.

**PRIORITIZATION & ALLOCATION — "The Global Heap" (dynamic malloc model, updated 2026-09-02):** portfolio risk is managed as one shared pool, not fixed per-trade % or a fixed position-count cap — replaces the prior "High-Conviction/Velocity" 25%/2-position split (same 50% total ceiling, allocation mechanics changed).

- **The Heap (unbreachable):** total concurrent exposure across ALL open bull-put-spread positions is hard-capped at **50% of net_liq** — unchanged from every sizing model used this session. Call `get_account_summary` (net_liq) and `get_account_positions` (open validated spreads — same leg-pair validation as before: same underlying/expiration, both PUTS, offsetting quantities, short strike ABOVE long strike). `heap_remaining = 0.50 × net_liq − Σ (over open validated spreads) of (width − credit_received) × 100 × contracts`. If `credit_received` isn't recoverable from `get_account_positions`, over-reserve conservatively using `width × 100 × contracts` instead (worst-case max loss — never under-reserve). **Unpaired or ambiguous legs (a naked short put sitting alone, a partial fill) are a real, unhedged risk, not an exclusion:** flag them "verify manually" as before, AND `BLOCKED — unpaired position, resolve before new allocation` for the ENTIRE scan — do not run the allocator or emit any new executable directive while one exists. A naked short's worst case (strike × 100 × contracts) isn't a number the heap accounting can safely net against a defined-risk spread's max loss, so the safe response is to halt new risk-taking until a human resolves it, not to estimate around it. **Freeing capital is automatic, no separate bookkeeping:** a position that hit its GTC profit-take or was closed by `exit-guard.sh` simply no longer appears in `get_account_positions` on the next scan, so its capital is already back in `heap_remaining`.
- **Ranking (this scan's PRIME survivors only — not a lookback across days; typically 0–3 names, so this is a light tiebreak layer, not a state machine):** rank by R/R at each candidate's PRIMARY (widest-clearing) width, **ascending** — lowest R/R first. Lower R/R means more credit collected per dollar of risk (R/R = width/credit − 1, so ascending R/R = descending credit/width — same ordering, stated both ways so this can't be inverted). The richest-priced setup gets first claim on the heap.
- **Dynamic block size per candidate (no static per-trade % or position-count cap; this is the "malloc"):** walking the ranked list top-down:
  1. Try the candidate's PRIMARY width. If its 1-contract max_loss (using the floor credit, width/3.5 — see HOW MUCH) exceeds `min(0.25 × net_liq, heap_remaining)` — checking against the per-trade ceiling too, not `heap_remaining` alone, so a width that would round down to 0 contracts under the per-trade cap is never selected — fall back through R/R VERIFICATION's cleared-widths list **from widest to narrowest** (R/R VERIFICATION *records* that list narrowest-first for display, but the allocator walks it in the opposite direction: try the next-widest cleared width below PRIMARY before ever dropping to a narrower one, since a wider fit keeps more credit relative to commissions and the $0.30 liquidity gate than jumping straight to the narrowest option). If NONE of its cleared widths fit `min(0.25 × net_liq, heap_remaining)` → `BLOCKED — heap exhausted` (distinct from BLOCKED-too-wide: the signal is real and would size fine with more capital, it's simply unavailable this round because higher-ranked candidates already claimed it).
  2. Once a width fits: `contracts = floor( min(0.25 × net_liq, heap_remaining) / max_loss_per_contract )`, at least 1 if it fits at all. **The `0.25 × net_liq` figure is a per-trade ceiling, carried over as an interpretive choice from the block-size examples in the request** (a $10-wide spread naturally costs ~20–30% of a $3k account, a $5-wide ~15% — this stops a single name from swallowing the entire heap even when it's the only or richest candidate that day; not explicitly requested, flagged here so it can be removed if a single name should be allowed the full 50%).
  3. Deduct `max_loss_per_contract × contracts` from `heap_remaining`, move to the next-ranked candidate, repeat until `heap_remaining` can't fit any remaining candidate's narrowest cleared width, or candidates run out.
- **Sector guard unchanged:** a candidate whose sector (from `data/universe.csv`) matches an already-open position, OR a higher-ranked candidate already allocated earlier in this same round, → `BLOCKED — sector correlation with <ticker>` (checked before allocation, same rule as before — just now also checked against this round's own higher-ranked picks, not only prior days' open positions).
- **Tail risk, stated once:** position count now floats by geometry (typically 2–5 names, depending on width/price) instead of a fixed cap. Total worst-case exposure is unchanged at 50% of net_liq. Single-name worst case is bounded by the 25%-of-net_liq per-trade ceiling above; two correlated breaches (a broad-market drawdown hitting multiple open names at once — the same scenario class the bear-track kill was grounded in) still costs up to 50% in one stroke. That risk doesn't disappear under this model, it's just sized per-trade by geometry instead of a blunt fixed %.

Then, per name, using its allocator result from above:

- **WHAT:** ticker, exact short/long put strikes, expiration date (the ~30 DTE expiry already chosen in R/R VERIFICATION — do not re-pick), which width the allocator selected (PRIMARY, or a FALLBACK forced by `heap_remaining` — see HOW MUCH), and the **SETTLED MA-150 value** for this name from this scan's `compute_signal.py` output (state it in $ — needed by the LIVE SANITY CHECK below).
- **WHEN (execution-window rule):** this scan runs inside the 12:00–13:00 ET execution window (19:00–20:00 Israel). Directive = `EXECUTE NOW` **only if** the PROVISIONAL pass (unsettled bar, no `--exclude-last-bar`) shows BOTH of: `above_ma150`, `near_ma150_support` — i.e. today's live bar is confirming the settled signal at support, not fighting it. If either is false on the provisional read → directive = `HOLD — provisional bar not confirming; re-evaluate next scan` (name which check failed). `volume_above_avg` is excluded because it compares partial-session provisional volume against a 20-bar full-session average, structurally biasing it toward failing at midday regardless of real participation; it is not a fair timing signal. This gates EXECUTION TIMING only — PRIME classification itself stays based on the SETTLED read, per the existing Timing section.
- **LIVE SANITY CHECK (mandatory, immediately before order entry — not a scan-time check):** the WHEN gate above is checked ONCE, at scan time. If you place the order more than a few minutes after reading this report, the setup can break in between — confirmed real 2026-09-10: BBIO/CSCO/FWONA/FWONK/TXN/URI all still confirmed `above_ma150`+`near_ma150_support` on the provisional pass at scan time (~12:15 ET), all had broken down further (RSI turning, support failing) by 13:47 ET the same session, a ~1.5hr gap, during a broad selloff — caught only because a separate liquidity gate happened to block those specific names first. Before submitting the order: pull ONE fresh quote (IBKR `get_price_snapshot` on the underlying, or a live TradingView check) and confirm current price is still ABOVE the SETTLED MA-150 value stated in WHAT. **If current price is at or below that MA-150 level — ABORT. Do not place the order.** (At-or-below, not strictly-below — matches the gate's own strict `above_ma150: close > ma150` requirement; a tie is a fail, same boundary rule as everywhere else in this pipeline.) State it as `ABORTED — support broken since scan (MA150 $X, scan-time price $Y, now $Z)`. This is a hard abort condition, not discretionary judgment.
- **AT WHAT PRICE:** entry limit credit = the verified mid credit from R/R VERIFICATION **at the width the allocator selected** (state $ — re-state it if a FALLBACK width was forced by `heap_remaining` instead of PRIMARY); minimum acceptable credit = that width/3.5 (the 1:2.5 floor, state $) — if fills would require accepting less, do not chase, skip the trade.
- **R/R restated:** print max loss ÷ credit; hard rule: if outside 1.5–2.5, NO directive is emitted for the name (even if it somehow reached this section) — it reverts to REJECT with reason "R/R outside 1.5–2.5 at directive stage".
- **HOW MUCH (position sizing — from the allocator above):** state the allocation arithmetic directly: `heap_remaining` before this candidate, width selected, `max_loss_per_contract` (computed with the **minimum acceptable credit, width/3.5 — the same floor used in AT WHAT PRICE — not the verified mid**; the entry order may fill anywhere from mid down to that floor, and sizing off mid would understate max_loss if the actual fill lands at the floor), resulting `contracts`, capital consumed (`max_loss_per_contract × contracts`), and `heap_remaining` after. **If the allocator marked this candidate `BLOCKED — heap exhausted` → state that instead of an order; never emit a 0-contract order.**
- **Macro context note:** if a major scheduled macro event (from the scan-start Market Context check) falls inside the ~30 DTE window, note it here for context (does not gate execution).
- **EXITS (mandatory in every executable block):**
  - Profit-take: place GTC buy-to-close at **20% of received credit** (captures 80% of max profit; state the $ price). Note: this 80%-capture target is the default baseline GTC order; exits remain dynamically manageable by the exit guard / discretion on momentum and market conditions.
  - Stop: close if the underlying CLOSES below the short strike (`thesis_invalidated` — the only hard-CLOSE price trigger, identical to `prompts/bull-put-spread-exit.md`'s exit guard). A close below MA150 alone is NOT a hard stop — it's the advisory `MA150_BREACH` RECOMMEND EXIT flag (locked 2026-09-05, final config: a Global-Heap-Allocator backtest found MA150-as-hard-stop catastrophic when paired with the loosened entry rule), monitored daily by `exit-guard.sh`. Human judgment call, not an automatic close.
  - Time stop: close at DTE ≤ 7 unconditionally UNLESS the position is underwater (`pct_max_profit_captured < 0`) with its thesis still technically intact, in which case it becomes a recommended (not forced) exit (`TIME_RISK`) with max loss stated and framed as a deliberate reversal bet.
  - Earnings risk: a position can separately trigger on imminent earnings date falling before expiry with price within 5% of the short strike (`EARNINGS_RISK`, recommended not forced), evaluated daily post-entry by `exit-guard.sh` (the entry scan's own research gate already covers earnings before entry).
- **RECORD SNAPSHOT TO FILL LOG:** For each PRIME spread, run `python3 $ARIA_HOME/scripts/fill_log.py snapshot --ticker <TICKER> --expiry <YYYY-MM-DD> --short <short_strike> --long <long_strike> --short-bid <short_bid> --short-ask <short_ask> --long-bid <long_bid> --long-ask <long_ask> --suggested-limit <suggested_limit> --source scan` (Bash) with the quotes the scan already fetched (no new IBKR calls), and with the suggested limit the report gives (or the mid credit if the report gives none). The step is non-blocking: if the command fails, add one line "fill-log: failed, <reason>" to the report and continue. This step never changes any gate, rank or recommendation.

Reminder: this is an advisory directive — the human places every order; NEVER use order tools.

## Output — TWO separate tables (prevents execution errors; live money soon)
Decision basis = the SETTLED (prior closed candle) state; flag PROVISIONAL (today's
unsettled) changes separately. Produce, in order:

- **Headline** (counts: prime / radar / rejects / finalists verified / how many tickers in prescreen shortlist).
  These three counts (prime/radar/reject) MUST equal the actual number of rows
  you write in Table 1, the actual number of rows in Table 2, and the actual
  count of tickers named across the Rejects section, respectively — compute
  the headline numbers AFTER the tables/rejects are written, by counting what
  you just wrote, never from a running tally kept during classification. A
  running tally drifts silently over ~150+ sequential classifications; a
  finished table's row count does not.
- **Market Context** (3–5 lines: VIX level, SPY vs its own MA150 trend, upcoming major macro events inside ~30 days).
- **Table 1 — 🟢 PRIME CANDIDATES (ready for execution):** ONLY stocks with
  `entry_confirmed: true` + strong structure that pass the MA-150 rule, have a
  **live-chain-verified** 1:1.5–2.5 spread via tiered strike search at/below MA-150
  (see R/R VERIFICATION), AND clear the qualitative research gate (all checks clear or
  unknown/unavailable without red flags). Evaluated in this order: a confirmed
  name with no compliant liquid spread (fails R/R and/or the liquidity gate
  across every tested strike) is a REJECT — full stop, it never reaches the
  IV/research checks below. Only a name that HAS a compliant liquid spread
  proceeds to IV/research: check 4 (SEC) downgrades that name to REJECT; any
  🔴 research flag on checks 1–3 or IV percentile below 30 (`IV_LOW`)
  downgrades it to RADAR instead. Table 1 rows are the ones that cleared every
  stage — these alone are execution-ready.
- **Table 2 — 🟡 RADAR / WATCHLIST (discretionary):** "setups in the making"
  (strong structure / weak trigger per rule 5), any "hidden gem" you flag via
  rule 6 (your own TA/price-action/IV), PLUS any research-gate downgrade from
  PRIME (checks 1–3 🔴 flag) or IV-percentile downgrade (`IV_LOW`) — briefly
  justify any override or flag. Watch-only.
- **📋 Trade Directives:** per-PRIME execution plan blocks (see TRADE DIRECTIVE section above).
- Columns:
  - **Table 1 (PRIME):** [Ticker] | [Daily Confirmation / why] | [MA-150 / Swing Low]
    | [Suggested Structure: Short/Long (short at/below MA-150)] | [Exact R/R & Credit,
    1:1.5–2.5] | [🔎 Research: status + one-line note] (e.g. "clear" or "earnings:
    unknown — verify manually").
  - **Table 2 (RADAR):** [Ticker] | [Daily Confirmation / why] | [MA-150 / Swing Low]
    | [Suggested Structure: Short/Long (short at/below MA-150)] | [R/R & Credit if
    priced, else "not priced — Phase A local classification only": a RADAR row
    reached here via rule 5's structure threshold or a rule 6 hidden gem
    WITHOUT joining the Phase B finalist set never had a live option chain
    pulled — do not invent an R/R or credit figure for it; only a row that
    actually went through R/R VERIFICATION (Phase B finalist, or a
    research-gate/IV-percentile downgrade from PRIME) has a real number here].
    List which checks are 🟢 vs 🔴 (+ override reason). Rows arriving
    via research-gate or IV-percentile downgrade must state it explicitly (e.g.
    "Research-gate downgrade: ANALYST_RED_FLAG — Morgan Stanley downgrade to Underweight, 2026-08-20"
    or "IV downgrade: IV_LOW — 26-week IV percentile 22% < 30 -- insufficient premium for the risk taken").
- **PROVISIONAL note**: any name whose live mid-session bar differs from its settled state.
- **Rejects**: grouped one-liners (below MA / no support / interval-reject). One
  grouped line: `prescreen-filtered: <prescreen_filtered_count> names (failed loose MA bands locally, never sent through IBKR)`
  plus prescreen "failures" listed with reasons. A `SEC_RED_FLAG` hard-reject
  or liquidity-gate REJECT gets its own clearly labeled one-liner naming the specific
  finding (e.g. "Liquidity gate: short put bid-ask $0.45 > $0.30" or "Liquidity gate: long put open interest 42 < 100",
  not lumped anonymously with technical rejects). This section is exactly the
  set counted in the Headline's reject count and in `reject-tickers-named`
  below -- Phase B tool-call failures do NOT belong here (see Failures below).
- **Failures** (only if SIGNALS_FAILED > 0): list each Phase-B ticker where a
  tool call itself broke (exception, timeout, garbage response) with why, in
  its own subsection separate from Rejects. Never counted in the Headline's
  reject count or in `reject-tickers-named` -- it never got a definitive
  answer, so it isn't a REJECT. Omit this subsection entirely when
  SIGNALS_FAILED is 0.
- **Near-miss annotation (INFORMATIONAL ONLY; owner-approved measurement
  experiment, 2026-10-26; omit this subsection entirely when there is nothing
  to print):** its own subsection after Failures, NEVER inside Rejects and NEVER
  counted in the Headline, in `reject-tickers-named`, or in any of the five
  final lines. It NEVER changes a classification, a counter, a PRIME decision
  or a directive: the name stays a liquidity-gate REJECT exactly as step 6
  says. It measures whether the fixed $0.30 gate rejects trades that look fine
  once cost is compared with credit and depth. It is NOT a recommendation and
  must not be worded as one.
  For each finalist that (a) was rejected ONLY by the liquidity gate (step 6)
  and (b) has `entry_confirmed: true` on the SETTLED read: using ONLY quotes you
  ALREADY pulled in steps 4-7 (no extra tool calls, no new strikes, no new
  expiry), look at the tested put pairs whose short strike is at or below
  MA150. At MID prices (`mid = (bid + ask) / 2`) compute `credit_mid = short
  mid - long mid` and `rr_mid = (width - credit_mid) / credit_mid`. Pick the
  pair whose `rr_mid` is inside 1.5-2.5 (if several, the deepest/safest short
  strike). If no tested pair has `rr_mid` inside the band print
  `NEAR_MISS_NONE: <TICKER> no tested pair in the R/R band at mid`. Otherwise
  print exactly ONE line of this form (fields in this order, one space
  between tokens):
  `NEAR_MISS_COST: <TICKER> short <K_s> long <K_l> exp <YYYY-MM-DD> credit_mid <x.xx> natural <y.yy> cost_pct_credit <z>% cost_pct_max_loss <w>% rr_mid <r.rr> min_size <n|na> cost_rule_pass <YES|NO|UNKNOWN>`
  where `natural = short bid - long ask`, `cost = credit_mid - natural`,
  `cost_pct_credit = cost / credit_mid`, `cost_pct_max_loss = cost / (width -
  credit_mid)`, `min_size = min(short put bid_size, long put ask_size)` from the
  `bid_ask` response (`na` if absent), and `cost_rule_pass` = YES only if
  `cost_pct_credit <= 50%` AND `cost_pct_max_loss <= 25%` AND `min_size >= 10`;
  NO if any of those fails; UNKNOWN if `min_size` is `na`. The thresholds are
  provisional; do not tune them per name.

After the report, emit these FIVE lines, each on its own line, in this exact
order, as the literal last thing you output:

SCREENER_CONSTITUENTS: SYM1,SYM2,SYM3,...   (every shortlist ticker spelled out, comma-separated. Never a count: `SCREENER_CONSTITUENTS: 156` fails the wrapper's membership check and the whole run is marked FAILED, as on 2026-12-17.)
SIGNALS_COMPLETED: <MUST be computed as (the exact number of tickers you just
  listed in SCREENER_CONSTITUENTS above) minus SIGNALS_FAILED below — count the
  comma-separated symbols you just wrote, do not use a separately-remembered
  running tally from classifying tickers one by one. This is the same number
  that must equal prime-rows + radar-rows + reject-tickers-named from the
  Headline check above; if your Headline counts and this number disagree,
  recount both from what you actually wrote before emitting either.>
SIGNALS_FAILED: <count of tickers you could NOT reach ANY definitive answer for — a genuine tool exception, timeout, or empty/malformed response where you got nothing usable. A shortlisted ticker missing from prescreen's JSON entirely also counts here>
FINALISTS_VERIFIED: <count of finalist tickers where Phase B reached a definitive, final answer — REJECT, RADAR, or PRIME. This INCLUDES `insufficient_data` (compute_signal.py ran and told you there weren't enough bars — that's a real, final REJECT reason, not a failure) and "no contract found" (search_contracts genuinely returned nothing — also a real, final REJECT reason). The litmus test: if you can write a REJECT reason for the ticker, it counts here, NOT in SIGNALS_FAILED>
FINALISTS_VERIFIED_TICKERS: <comma-separated list of the exact tickers counted in FINALISTS_VERIFIED above — the wrapper compares this set (not just the count) against the prescreen-derived expected finalist set, so it must name every one, no substitutions>

**Litmus test for SIGNALS_FAILED vs a REJECT (applies in both Phase A and Phase B):**
if you have ANY definitive answer to report — including "insufficient data",
"no contract found", "below MA-150", or any other concrete reason — that ticker
is COMPLETED/VERIFIED with a REJECT classification, never FAILED. SIGNALS_FAILED
is reserved ONLY for a ticker where a tool call itself broke (exception, timeout,
garbage response) and you have nothing to write down at all.

SCREENER_CONSTITUENTS = the shortlist tickers. SIGNALS_COMPLETED +
SIGNALS_FAILED MUST equal the length of the prescreen shortlist (not the full
universe). Any ticker reaching a definitive Phase B outcome (including
prescreen failures routed to Phase B) is counted by that Phase B outcome (not
excluded from the counters). Reserve SIGNALS_FAILED strictly for tickers where a
tool call genuinely failed/errored and no result could be obtained at all — not
for tickers correctly screened out by a legitimate prescreen or Phase B gate.
If any shortlisted ticker failed, list which ones and why in a
separate **Failures** subsection — NOT inside the Rejects section, and NOT
counted in the Headline's reject count: a failed ticker never got a
definitive answer, so it isn't a REJECT, and folding it into "reject-tickers-
named" would make that count (which SIGNALS_COMPLETED must equal alongside
prime-rows + radar-rows) inconsistent with SIGNALS_COMPLETED itself, which
excludes it. Do NOT silently drop it from the report — list it in Failures,
just never in the reject tally. SIGNALS_FAILED > 0
means the run is treated as a failure by the wrapper script even if the report
body looks complete — this is intentional: a genuine tool-call breakage must
never be reported as a clean run. `insufficient_data` and "no contract found"
are NOT tool-call breakages — see the litmus test above.

FINALISTS_VERIFIED must equal the count of (prescreen entry_confirmed==true tickers)
+ (prescreen failures count) MINUS any finalist counted in SIGNALS_FAILED (a genuine
tool breakage never reaches a definitive answer, so it cannot be counted here). With
SIGNALS_FAILED == 0 the two sides match exactly; the wrapper treats any shortfall as a
failed run. Don't route fewer names to Phase B than prescreen's data implies.
FINALISTS_VERIFIED_TICKERS must be exactly that same
set of tickers (order doesn't matter, the wrapper sorts both sides) — matching
the count alone is not enough; the wrapper checks membership too, so silently
swapping one expected finalist for an unexpected one fails the run even if the
count still lines up.
