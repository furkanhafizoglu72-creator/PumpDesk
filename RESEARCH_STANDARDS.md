# OHLCV Research Standards

These rules apply to every BTCUSDT, ETHUSDT, and SOLUSDT OHLCV strategy experiment.
They must be fixed before inspecting the locked test results.

## 1. Dataset boundaries and leakage prevention

- Use chronological data only. Never shuffle candles.
- Separate data into training, validation, and a final locked test period.
- Fit indicators, thresholds, and all tunable parameters using training/validation data only.
- Do not inspect locked-test metrics, charts, trades, or errors while selecting a strategy.
- A signal calculated from a candle close may execute no earlier than the next candle's open.
- Any feature at time *t* must use information available at or before *t*. Document warm-up handling.
- Validate timestamp order, duplicate candles, OHLC consistency, missing intervals, and symbol/interval alignment before running.

## 2. Pre-registered acceptance criteria

Before each experiment, record the strategy, symbols, timeframe, date ranges, parameter search space, number of attempted configurations, cost assumptions, and pass/fail thresholds.

Initial research defaults (change only before a new experiment, never after seeing its results):

- At least 30 completed trades in each reported evaluation segment. Below this, label the result **insufficient evidence**, not a pass.
- Maximum peak-to-trough drawdown no greater than 20% for a strategy to pass the initial risk screen.
- Report net performance after all modeled costs against buy-and-hold over the exact same timestamps.
- A strategy must either exceed buy-and-hold net return without exceeding its drawdown, or deliver lower drawdown with a clearly reported return trade-off. Do not call a lower-return strategy superior based on return alone.
- Report results per asset as well as any aggregate. Do not hide a failing asset inside a portfolio average.

These are screening defaults, not guarantees of future performance. Record any justified change before starting a fresh experiment.

## 3. Baselines and metrics

- Compare each strategy with buy-and-hold using identical start/end timestamps and starting capital.
- Apply comparable execution and cost assumptions to the baseline where applicable.
- Report net return, annualized return where meaningful, maximum drawdown, trade count, exposure/time in market, win rate, average win/loss, expectancy, and fees/slippage paid.
- Include risk-adjusted measures such as Sharpe and Sortino only with their sampling frequency and annualization assumptions stated.
- Show the equity curve and drawdown series; report per-symbol results.

## 4. Walk-forward evaluation

- Evaluate multiple chronological rolling or expanding windows.
- Keep each window's training period strictly earlier than its evaluation period.
- Report each window separately and summarize dispersion; do not report only the best window.
- Include rising, falling, and sideways market conditions where the available history permits.
- Any parameter update must use only information available before that window's evaluation period.

## 5. Multiple-testing control

- Persist every attempted parameter configuration and its result, including failed and discarded trials.
- Report total configurations tried, selection procedure, and whether any manual tuning occurred.
- Prefer a small, predeclared search space. More trials increase selection bias and reduce confidence in the best observed result.
- Do not repeatedly tune against the final test period.

## 6. Locked test is one-use

- Open the final locked test only after the strategy, parameters, thresholds, and analysis plan are frozen.
- Treat the first inspection of locked-test results as consuming the test.
- If the result motivates any strategy, parameter, feature, or rule change, the old locked period becomes development data. A new untouched period is required for a fresh final test.
- Never describe a reused test period as out-of-sample confirmation.

## 7. Cost and liquidity stress

- Include realistic commissions, spread, and slippage in the base case; state assumptions and data source.
- Run a stress case with commission and slippage doubled.
- Report whether net return remains positive and how drawdown and trade expectancy change.
- Reject or flag strategies whose edge disappears under modest cost stress.
- Model liquidity constraints where data is available. Do not assume every signal can fill at the candle open or at unlimited size; disclose limitations where order-book/volume impact is not modeled.

## 8. Reporting and claims

- Distinguish in-sample, validation, walk-forward, and locked-test results.
- Always disclose sample size, dates, costs, configuration count, and known data limitations.
- A backtest is research evidence, not proof of future profitability. No strategy passes solely because its historical total return is high.
- Do not enable live trading as a consequence of a backtest pass. Paper-trade and review operational risks separately.
