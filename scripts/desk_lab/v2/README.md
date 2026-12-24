# Locked comparison, July 1 to December 23, 2026

Keep P1 for research only. Reject P2. See PROTOCOL.md and outcome.json.
P1 is the unmodified spot.py baseline. On the fresh sample 18 of 28
closed positions were positive and 80 became 86.29 USDT, or 85.39
with doubled fees and friction. This falls short of 30 closes and includes
two SOL exit notionals below the assumed 10 USDT entry minimum. Historical
lot and minimum filters are unverified. P1 fell to 76.43 in the prior check.
No new positions in November or December. The P2 challenger fell to
75.86 in the fresh period. No actual orders or further tuning.

The new archive is third-party data from MurrayMint7/historical-crypto-data.
Get the exact revision and expected file digests from data_manifest.json.
Save each data/{symbol}USDT/{interval}/2026.parquet into RAW as
m{symbol}2026.parquet for 1h and m{symbol}202630m.parquet for 30m.
Both resolutions share an upstream source. This checks consistency, not
independent accuracy. prepare.py requires pandas, numpy and pyarrow.
The checked inputs have 5024 complete hours each, with no imputation.
The same 1h files for ADA, BNB, DOGE, TRX, XLM and XRP are optional.
Their isolated transfer results are exploratory, each below 30 trades.
Do not sum their balances. The BTC feed supplies a regime filter only.
Use the exact parent lab history for OLD. TRAIN is OLD cut before 2025.
The following commands from the project root are audit reruns. The
chronological holdout has been consumed and cannot become fresh again.

```sh
export PYTHONPATH=src:scripts/desk_lab:scripts/desk_lab/v2
D=scripts/desk_lab/v2
python "$D/prepare.py" "$RAW" "$FRESH"
python "$D/select_rule.py" "$TRAIN" /tmp/p2-lock.json
cmp /tmp/p2-lock.json "$D/lock.json"
python "$D/evaluate_locked.py" "$OLD" "$FRESH" /tmp/p2-run.json
python "$D/verify_results.py" "$FRESH" /tmp/p2-run.json /tmp/p2-audit.json
cmp /tmp/p2-audit.json "$D/outcome.json"
python "$D/transfer.py" "$FRESH" "$RAW"
python -m unittest test_desk test_v2
```

The early ranking reuses the same 18 designs, it adds no new variants.
Count resets are separate independent portfolio simulations. The extra
by-asset arrays contain closed count, winning count and realized PnL in USDT.
Exposure counts both fill bars. The ratio in prior_audit divides total
positive PnL by absolute negative PnL. Double costs can change order sizes
and the trade path. Re-running a file hash check expects LF and the original
serialization. Tests do not validate live venue behavior.

## Reading

- https://www.nber.org/papers/w24877
- https://www.sciencedirect.com/science/article/pii/S1057521921002349
- https://link.springer.com/article/10.1007/s11408-025-00474-9
- https://www.sciencedirect.com/science/article/abs/pii/S1544612320304414
- https://github.com/binance/binance-spot-api-docs/blob/master/filters.md
