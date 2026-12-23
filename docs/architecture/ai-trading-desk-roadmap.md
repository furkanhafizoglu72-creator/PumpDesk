# PumpDesk AI Trading Desk — Architecture Roadmap

## Product objective

Build one observable, continuously operating research and paper-trading desk that discovers market conditions, proposes explainable strategies, evaluates them against untouched historical data, applies deterministic risk controls, and records every decision. The first delivery target is BTCUSDT, ETHUSDT, and SOLUSDT on Binance Spot data. This roadmap does not authorize live orders.

## Design principles

1. Reuse PumpDesk's existing agent seats, event ledger, strategy lifecycle, risk controls, scheduler, and paper execution wherever they meet the requirements. Do not create a parallel framework.
2. Deterministic code owns prices, indicators, sizing, accounting, order simulation, limits, and kill switches. AI agents may research, explain, compare, and propose; they cannot override risk controls or directly hold exchange credentials.
3. Every input and output is timestamped and reproducible. Persist data source, symbol, timeframe, strategy/version, parameters, fees, slippage, run ID, and software version.
4. Fail closed on stale, missing, malformed, or inconsistent market data. Never silently forward-fill candles or assume unlimited liquidity.
5. Keep the final locked test isolated. Any tuning after inspecting it consumes that test period.
6. Paper trading remains the only execution mode until separate operational, security, and user-approval gates are satisfied.

## Target architecture

### A. Market data gateway
- Historical: verified Binance Spot OHLCV archives; checksum, schema, continuity, duplicate, timestamp, and OHLC validation.
- Streaming: a single normalized market-data interface; use CCXT for supported exchange REST/WebSocket access where appropriate. Evaluate Cryptofeed only if CCXT cannot provide required feed quality or order-book depth.
- Normalize timestamps to UTC milliseconds and retain raw source metadata.
- Track freshness, sequence gaps, reconnects, and data-quality state. Stale data blocks new paper entries.

### B. Research store and event ledger
- Keep the existing canonical ledger as the source of truth for decisions and execution events.
- Evaluate DuckDB as an analytical store for large historical candle/trade datasets and reproducible research queries; do not duplicate operational state into it.
- Partition research data by venue, symbol, timeframe, and date. Record dataset hashes and ingestion manifests.

### C. Deterministic analytics
- Compute indicators and features in Python with explicit lookback and timestamp semantics.
- Evaluate TA-Lib only as an optional acceleration/indicator dependency after comparing indicator values and licensing/build constraints. No opaque indicator behavior.
- Classify market regime using transparent trend-strength and realized-volatility measures. Require consecutive confirmations and log every regime switch.
- Produce the same feature values from the same input data and code version.

### D. Research agents
- Head Agent: routes bounded research tasks and summarizes evidence; it cannot place orders or bypass gates.
- Market Hunter: ranks candidate anomalies with timestamped evidence, estimated edge, and estimated costs.
- Strategy Factory: turns a candidate into a versioned, one-sentence rule with entry, exit, stop, and rationale. It only writes proposals.
- Verifier: checks data provenance, leakage, cost assumptions, sample size, and report completeness.
- Existing PumpDesk specialist seats remain in place; map their current responsibilities before adding any new agent. Do not create duplicate seats merely to reach a target agent count.

### E. Backtest and selection
- Use the existing OHLCV engine as the first execution model, subject to full test validation.
- Build chronological train / validation / locked-test partitions and walk-forward windows. No shuffled splits.
- Execute signals no earlier than the next candle open; model fees, spread, slippage, and conservative fill limits.
- Compare against buy-and-hold on identical timestamps; report trade count, exposure, net return, drawdown, expectancy, and clearly specified Sharpe/Sortino assumptions.
- Run doubled-cost stress tests. Label low-trade-count results as insufficient evidence.
- Keep a complete experiment registry including failed configurations and number of trials.
- VectorBT may be benchmarked for research speed, but it must not become a second source of execution truth. Reconcile results against the canonical engine before relying on it.
- QuantStats may be used for report generation only after its outputs are reconciled with independently calculated metrics.

### F. Portfolio and risk wall
- Risk checks are deterministic, independent of AI, and run immediately before every simulated order.
- Enforce position/notional caps, per-trade loss limits, portfolio drawdown stops, exposure limits, stale-data blocks, duplicate-order prevention, and global halt.
- Portfolio optimization (including skfolio) is deferred until individual strategies have credible out-of-sample evidence and reliable covariance inputs. Optimization must never increase hard risk limits.

### G. Paper execution and operations
- Paper broker consumes normalized market data and approved strategy intents; it never sends exchange orders.
- Record intended price, simulated fill, fees, slippage, rejected orders, and reason codes.
- Run scheduled jobs through the repository's existing scheduling mechanism if it satisfies reliability requirements. Add APScheduler only if there is a demonstrated gap; all jobs need idempotency, locking, retry/backoff, heartbeat, and failure alerts.
- Add a kill switch and restart/recovery tests before any unattended 24/7 paper run.

### H. Trading Desk UI
- Use TradingView Lightweight Charts for chart rendering if compatible with the chosen frontend and license.
- Dashboard panels: market/regime status, ranked opportunities, strategy versions, backtest evidence, paper positions, equity/drawdown, risk state, agent activity, data freshness, and event/audit log.
- UI is read-only with respect to risk limits. Any future configuration changes require explicit authenticated approval and audit logging.

## Integration decisions for the ten suggested projects

| Project | Decision | Boundary |
|---|---|---|
| TradingView Lightweight Charts | Adopt for charts | Visualization only; not a data or execution authority |
| APScheduler | Evaluate against existing scheduler | Do not add a second scheduler without a proven need |
| DuckDB | Adopt for analytical research datasets if benchmarks confirm value | Not the operational ledger |
| QuantStats | Optional reporting adapter | Independently verify metrics |
| skfolio | Defer | Only after robust multi-asset evidence |
| TA-Lib | Evaluate | Deterministic indicators; validate outputs and install footprint |
| VectorBT | Benchmark, do not replace canonical engine yet | Research acceleration only |
| Freqtrade | Evaluate as an alternative paper-execution adapter | Avoid duplicating PumpDesk's strategy/risk lifecycle |
| CCXT | Preferred exchange connectivity candidate | Read-only market data initially; paper broker remains internal |
| Cryptofeed | Conditional alternative/supplement | Add only if required feed/order-book coverage is missing |

## Delivery gates

### Gate 0 — Repository and test integrity
- Run the full project checks and full test suite in Python 3.12.
- Fix all failures; capture exact commands, counts, and output.
- Keep the current OHLCV PR draft and do not merge before review.

### Gate 1 — Historical data foundation
- Download BTCUSDT, ETHUSDT, SOLUSDT data with verified checksums.
- Produce per-symbol manifests and continuity reports.
- Resolve missing months explicitly; never fill gaps silently.

### Gate 2 — Research validity
- Implement train/validation/locked-test separation, experiment registry, same-range buy-and-hold, doubled-cost stress, walk-forward, and risk metrics.
- Add tests for leakage, split boundaries, cost stress, and report reproducibility.

### Gate 3 — Paper loop
- Connect approved strategies to paper execution through the deterministic risk wall.
- Run continuous paper tests with restart, stale-feed, duplicate-event, and kill-switch fault injection.

### Gate 4 — Desk interface
- Build the live status dashboard from persisted events and market data.
- Ensure every displayed signal, position, and metric links back to its source event/run.

### Gate 5 — Operational review
- Review security, monitoring, recovery, data licensing, exchange terms, and risk limits.
- Live execution is out of scope for this roadmap and requires a separate explicit decision.

## Immediate next actions

1. Confirm the latest Codespaces `make check` and pytest results; the last screenshot showed pytest starting but not its final summary.
2. Review the current OHLCV branch against this roadmap and close the highest-risk research-validity gaps before downloading large datasets.
3. Only then ingest real market data and generate baseline reports.
