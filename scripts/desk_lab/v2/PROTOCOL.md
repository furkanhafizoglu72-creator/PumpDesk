# P2 • Frozen evaluation plan

This is a new spot experiment with BTC, ETH and SOL, one-hour bars, UTC.
A trial is one combination of trend window (10 or 30 days), entry (24h
momentum, prior 72h breakout, or 24h mean recapture), and exit (balanced,
lock or fixed). The 18 trials of the older desk remain in its own file.
Only July 2023 through December 2024 is eligible for tuning. First rank using
the first year, check the next six months, then rank using the 18 months.
Use three six-month resets and one continuous run. Require at least 30
completed positions on the continuous development run. Prefer candidates with
positive net and doubled-cost results, a majority profitable, at most 10%
drawdown and at least two profitable half-years. Rank by median stressed
half-year gain, then worst stressed half-year gain, then stressed total.
January 2025 through March 2026 is a previously inspected diagnostic only.
Keep the selected settings fixed even if it loses.

Fresh check: July 1 through December 23, 2026 inclusive, starting with 80 USDT
flat. Use May 28 16:00 through June 30 for warmup only. No bridging the
April/May gap. Use the exact source pinned in data_manifest.json.
Compare P2 with the prior frozen 30d-momentum-10-6, cash, 30 USDT equal
buy-and-hold plus 50 cash, BTC-only and equal buy-and-hold. Report the
actual balances and maximum hourly-close drawdown, net fees, slippage,
frequency, time exposed, PnL per trade and results under doubled costs.
A research pass requires more than half positive closed positions, at least 30,
positive net after costs and stress, at most 10% drawdown, beating restricted
hold and the prior rule in base net returns. Failure of any gate blocks a
promotion. A fresh result is one use. No confirmation claim for reused data.
The optional additional fixed 6-coin comparison is excluded from selection
and the primary test. Never switch to a different basket after seeing results.

Signals check completed candles every four hours. Require BTC and asset
above rising averages, positive volume, and sufficient previous hour turnover.
One new entry per scan, selected by trailing 24h change. Up to three open
lots, 24-hour cooldown after exit, no additions. Risk budget per order 0.9%
of equity, total planned risk 1.8%. Size capped at 25% per asset. Use 10 USDT
minimum, including at modeled stop. Daily loss of 5% blocks new entries.
Pause entries for the rest of the run after a 10% close drawdown. Orders to
reduce risk remain active. Cost each way 10bp commission and 5bp execution
friction including assumed half-spread. Charge both twice under stress.
Funding, tax, order-book depth, outages and exchange-specific historical
precision unavailable. Assumed base steps 0.00001 BTC, 0.0001 ETH, 0.001 SOL.
One position is one result. Market stop gaps use the worse open. Ambiguous
intrabar hits use the stop first after handling opening gaps. Stops updated
from completed closes only. Exit at 14 days or final close if still held.

Balanced stop = trailing 14-day mean daily true range divided by the
last close, clipped to 2.5–6.5%. Target 1.2 times stop. Lock uses the same
stop, 2 times target and after a close at least 0.8 risk units up, locks 0.3
units and trails 1 unit below the best close. Fixed uses 5% / 6%, no trail.
No parameters or scoring updated after the first evaluation.
