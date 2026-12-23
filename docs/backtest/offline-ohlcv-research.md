# Offline OHLCV research baseline

This feature is an isolated historical-research path. It does not connect to
wallets, exchanges, the Solana runtime, paper execution, or live order routing.

## 1. Download Binance Spot candles

The downloader fetches monthly public Spot kline archives and their SHA-256
sidecars, verifies the archive bytes, rejects unsafe ZIP member paths, and
extracts one CSV per symbol/month.

```bash
python scripts/download_binance_klines.py \
  --symbols BTCUSDT ETHUSDT SOLUSDT \
  --interval 1h \
  --start-month 2020-01 \
  --end-month 2026-11 \
  --output data/ohlcv
```

A missing monthly archive is reported as SKIP (404). Other HTTP or integrity
errors stop the run. Do not silently fill missing months; resolve them or
backtest continuous segments separately.

## 2. Run an offline holdout report

Run the CLI on one continuous monthly CSV or a separately consolidated CSV:

```bash
python scripts/run_ohlcv_backtest.py data.csv \
  --format binance --interval-seconds 3600 \
  --strategy sma --fast-window 12 --slow-window 48 \
  --fee-bps 10 --slippage-bps 5 \
  --output reports/btcusdt-1h-holdout.json
```

Use `--format standard` for a CSV with a header containing timestamp, open,
high, low, close, and volume. Timestamps may be epoch seconds, milliseconds,
or supported microseconds. The loader validates OHLCV consistency, ordering,
alignment, and gaps. A gapped dataset is refused.

The report evaluates only the final chronological 20% of the time span.
Signals are evaluated on completed candles and filled at the next candle open.
The final open position is marked out at the final close with configured
slippage and fees.

## 3. Research limitations

- The supplied SMA and mean-reversion rules are transparent baselines, not
  optimized or approved trading strategies.
- The train partition is used only as indicator warm-up/context; no parameter
  search or model fitting is performed by this CLI.
- Results are sensitive to exchange fees, spread, slippage, liquidity,
  survivorship, market regime, and candle granularity. This baseline does not
  model market impact, funding, borrow, shorting, partial fills, or exchange
  outages.
- A positive historical return is not evidence of future profitability.
- Every reported metric must be interpreted together with trade count, exposure, drawdown, and the exact fee/slippage assumptions; do not select parameters on the holdout partition.
- This OHLCV research path is not yet integrated with PumpDesk's Solana
  Strategy/Intent runtime. Do not interpret it as validation of that runtime.
- No live trading is enabled or introduced by this feature.
