# Kalshi paper-trading research lab

This repository runs an hourly **read-only market scanner** and publishes a mobile-friendly watchlist.

**No order placement, real-money trading, secrets, or broker account connections.**

## What is automated
- Fetch public Kalshi markets and filter by volume and indicative spreads.
- Publish a dashboard using GitHub Pages.
- Evaluate **independently supplied, timestamped forecasts** from `data/forecasts.csv`.
- Record paper entries for forecasts with a conservative estimated margin; check settlement on later runs.

## What is NOT automated
- No validated or independently calibrated profitable forecast model exists yet. The experimental NFL path uses ESPN FPI plus a separately quoted sportsbook line; these can still be wrong or stale.
- A paper entry is **not proof of an executable fill**. Order book depth, latency and exact fee schedule must be verified before a serious performance study.
- The fee assumption in the journal is **3 cents per contract total** for illustration, not a quoted Kalshi fee.

## How to add a forecast from your phone
Edit `data/forecasts.csv` on GitHub. Fields:

`ticker,yes_probability,forecast_utc,forecast_source,reason`

Example format (NOT a recommended trade):

`TEST-TICKER,0.64,2026-10-08T17:00:00Z,Independent source name,Documented model and evidence`

Entries must name a real active Kalshi ticker, include independently justified probability and source, be no older than 2 hours, and precede market close. The engine only considers an entry if after estimated fees its estimated edge is at least 8 percentage points. One position max per ticker. Do not fabricate sources or historical timestamps.

GitHub Actions > 'Scan Kalshi paper markets' > Run workflow starts a manual scan. Scheduled scans are hourly but can be delayed.

## Public visibility
This repository and its GitHub Pages site are public: do not enter private account information, passwords, API tokens, or investment account data. Results are research, not investment advice.

## Independent weather research (new)

The cloud workflow now runs `weather_research.py`, pulling GFS ensemble forecasts for Salt Lake City, New York City, and Chicago. It records tomorrow's estimated high temperature and example threshold probabilities in [`data/weather_research.csv`](data/weather_research.csv). These are **uncalibrated weather-model probabilities**, not LLM-generated signals and not verified against Kalshi settlement rules. No Kalshi contracts are auto-matched or paper traded by this module. Before any market-linked simulation, verify the exact observation station, reported statistic, market range boundaries, cutoff time, model calibration, and costs. If the weather source is unavailable the workflow may fail rather than show invented predictions.

## Weather research audit upgrade

`weather_audit.py` records timestamped contract-price/forecast observations in `data/weather_history.csv`, retaining a rolling 30-day window. It calculates **illustrative** one-contract taker fees using the general Kalshi fee formula; it does not check series-specific fee exceptions or orderbook fills. **These observations are not paper trades.** Calibration and exact station/date/contract-rule verification have NOT been completed, so automatic paper entry from weather research remains disabled. Only after forward-logged predictions are compared with exact official settlement observations should performance be claimed. Public repository files show all recorded research.

## Forecast-versus-market baseline (October 2026)
The outcome checker now stores both weather-ensemble Brier scores and a **rough market-price reference** score for the earliest saved quote per ticker. The reference is calculated as YES ask divided by (YES ask + NO ask); this normalizes two asks, **not** a validated midprice or a true executable consensus probability. Lower Brier score is better. Only finalized YES/NO markets receive scores, and contracts tied to the same day's temperature are correlated; do not treat them as independent samples.

### Mandatory validation gate before any weather paper trade
- Confirm the exact official weather station and NWS climate-report product named in each Kalshi market's rules.
- Align the forecast with the *local standard-time* observation day (DST days can run 1:00am to 12:59am the next day in civil clock time).
- Apply exact inclusive/exclusive temperature boundaries and official integer temperature reporting/rounding.
- Backtest calibration **out of sample** over multiple independent city-days, not just multiple contracts from the same day.
- Capture actual orderbook depth at signal time, not merely ask quotes; verify series-specific fees.
- Keep snapshot timestamps immutable and separate unverified research from hypothetical executable fills.

Until all checks pass, **weather contracts stay OBSERVATION_ONLY**, with no automated paper entries or claims of demonstrated profit.

## Android Paper Trade Ticket
The GitHub Pages dashboard now links to `paper-ticket.html`. This is a manual **simulation**, not a Kalshi order or fill. Research candidates are refreshed into `docs/candidates.json` on each cloud run. The ticket preloads the last observed YES/NO asking prices as editable assumptions; those can be stale and are NOT verified executable. The user selects side, assumed fill price, quantity (1–20), and estimated fees before explicitly saving a record.

Paper tickets are stored **only in that device/browser's localStorage**, not in GitHub. They are not settled, graded, synchronized, or linked to a live account. CSV export is provided for backups. Browser-data clearing or private mode may erase them. The trading permission surface is deliberately absent: no API keys, account access, exchange orders, or real-money workflows.

## Install as Android app
The GitHub Pages dashboard now provides a manifest, 192/512px neon-green chart PNG icons, `display: standalone`, and a network-first service worker. After the **next successful GitHub Actions run** generates and publishes the PNG files, open the Pages URL in **Chrome** on Android, use Chrome's ⋮ menu and select **Install app** (or **Add to Home screen** where offered). Launch from the new installed icon. The old Shortcut Maker icon still launches DuckDuckGo and should be removed only after testing the Chrome-installed app.

Offline is limited to previously loaded app pages. Market data remains network-dependent, so do not rely on cached prices. Paper ticket data is browser-local: orders saved previously through DuckDuckGo or Shortcut Maker **will not automatically transfer** into Chrome's installed app. Export CSV from the old browser if needed. This is still read-only research and locally simulated orders.


## Experimental NFL paper research (November 28, 2026)

The scheduled scanner now runs `nfl_experimental_forecasts.py` before `paper_engine.py`. This research-only generator restricts itself to exact NFL game-winner tickers, upcoming unstarted games, ESPN public matchup projections, an ESPN-listed bookmaker's two-sided moneyline (vig normalized), and the public Kalshi market's current YES ask and displayed ask size. An experimental candidate requires ESPN model and bookmaker probabilities within 7.5 percentage points and an illustrative after-3-cent edge of at least 8 percentage points. The lower of the two independent probabilities is recorded; a game produces at most one candidate. Missing data or mismatches result in no entry, never guessed values.

Any qualifying virtual position is marked `EXPERIMENTAL` in the GitHub paper journal. There is no calibrated forecast edge, exchange order, real-money risk, proven liquidity, or guaranteed fill. Exact market-level fee exceptions, model updates after injury announcements, sportsbook timestamp reliability, and settlement-source matching still require further verification. The existing max $5 per-position and max $100 open-risk limits apply. See `docs/nfl_experimental_forecasts.json` for candidate rejections. New manual entries in `data/forecasts.csv` also trigger a scan; no private credentials are needed.


## Forward observation and pregame safeguards

A zero qualifying-forecast count can mean the independent source was retrieved but no sufficient edge was found. NFL/NBA audit JSONs record the rejects; `data/sports_forecast_observations.csv` preserves the first mapped pregame observation per ticker for future validation, including negative decisions. It is not a trade ledger. Sports game-winner forecasts must include `espn_event_id=<numeric ESPN ID>; event_start_utc=<ISO UTC timestamp>;` in the rationale; the engine rechecks the independent event status, start and ticker before opening a paper position. Opposing team tickers share one exposure key, and generated conservative YES lower bounds are not inverted to manufacture NO signals. Fees, execution and calibration remain experimental. Weather status now explicitly separates all-contract Brier scores from one-representative-contract-per-city-day scores; their different denominators legitimately produce different scores.

Forward scoring: `sports_forward_score.py` selects one earliest pregame observation per ESPN game (separately for NFL and NBA), polls only past events for final exact-ticker outcomes, and reports Brier and log loss for ESPN and the independent normalized sportsbook line. Reports are exploratory, not certified calibration or settlement-source alignment. See `docs/sports_forward_accuracy.json` and `data/sports_forward_outcomes.csv`.


## Prospective sports shadow strategy comparison

The existing scan runs `sports_shadow.py` only after the exact-mapped NFL/NBA research audits. It freezes the first fresh, paired pregame snapshot per game and compares four separate one-contract simulation arms: bookmaker favorite control, model estimated net edge >= 0 cents, model estimated net edge >= 2 cents, and the existing strict gate. PASS is immutable too, so repeated scans cannot selectively enter an earlier passed match. Quotes are audit snapshots, not guaranteed fills; the general 3-cent fee is illustrative. Only exact selected finalized exchange ticker results settle a row. No backdated entries, real orders, claims of calibrated edge or changes to the primary $1,000 paper ledger. Arms share outcomes, so do not add their ticket counts or profits to report a combined portfolio. `data/sports_shadow_tickets.csv` and `docs/sports_shadow_report.json` are separate research results, not primary paper-trade tickets. Assess sample size, costs, exact settlement mapping and out-of-sample performance before considering policy changes.

## Category-balanced discovery and research routing

`market_breadth.py` adds exchange series metadata and a bounded, rotating query of open standalone markets by category on the existing scan. Catalog series counts include inactive templates; a single page per selected family is not full discovery. `docs/market_breadth.json` distinguishes original screening, additional screen passes, partial and failed lookups, exact exchange primary categories (when present), and a diverse close-soon/volume research queue. The original explorer uses exchange metadata where available and labels fallbacks as heuristics. The queue is not a forecast, recommendation, ticket, or guarantee of fit: every new family needs independently sourced, event-specific probabilities, settlement rules and cost checks. No changes to the primary paper ledger or existing entry rules.
