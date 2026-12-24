"""Run with PYTHONPATH=src python -m unittest discover -s scripts/desk_lab."""

import json
import unittest
from datetime import UTC, datetime, timedelta
from itertools import accumulate
from pathlib import Path

from examples import MOCK, NOW
from spot import Feed, Lot, Plan, Series, budget, filters, resolve, simulate
from veto import Tick, verdict, watch

from replay import FROZEN, verify

PLAN = Plan(30, "momentum", 10, 6)
ENTRY = Tick(0, 100.0, 100.0)
LEVELS = [0.2, 0.4, 0.6]


def synthetic():
    n = 2350
    dates = [datetime(2024, 1, 1, tzinfo=UTC) + timedelta(hours=i) for i in range(n)]
    cl = [100 + i * 0.02 for i in range(n)]
    series = Series(
        cl.copy(), cl.copy(), cl.copy(), cl.copy(), [1] * n, list(accumulate(cl, initial=0.0))
    )
    return Feed(dates, [series] * 3)


class SpotTests(unittest.TestCase):
    def test_frozen(self):
        path = Path(__file__).with_name("trials.json")
        self.assertEqual(verify(path).name, FROZEN)
        self.assertEqual(len(json.loads(path.read_bytes())["trials"]), 18)

    def test_future(self):
        feed = synthetic()
        original = simulate(feed, (2208, 2280), PLAN, daily=True)
        self.assertEqual(original[0]["trades"], 3)
        for i in range(2280, 2350):
            feed.assets[0].lo[i] = 1
            feed.assets[0].cl[i] = 1
        self.assertEqual(original, simulate(feed, (2208, 2280), PLAN, daily=True))

    def test_no_current_bar_in_signal(self):
        f = synthetic()
        self.assertTrue(all(filters(f, 2208, 0, PLAN)))
        f.assets[0].cl[2208] = 1
        f.assets[0].vol[2208] = 0
        self.assertTrue(all(filters(f, 2208, 0, PLAN)))
        self.assertFalse(all(filters(f, 2209, 0, PLAN)))

    def test_ambiguous_stop_first(self):
        lot = Lot(0, 1, 90, 106, 100)
        s = synthetic().assets[0]
        s.hi[0], s.lo[0] = 120, 80
        self.assertEqual(resolve(lot, s, 0, False), (90, "stop"))
        s.op[0] = 81
        self.assertEqual(resolve(lot, s, 0, False), (81, "gap"))

    def test_final_liquidation_and_costs(self):
        f = synthetic()
        base, _, rows = simulate(f, (2208, 2209), PLAN)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(t[3] == "end" and t[4] < 0 for t in rows))
        self.assertAlmostEqual(base["final"], 80 + 31.5 * (0.999 * 0.9995 / (1.001 * 1.0005) - 1))
        self.assertLess(simulate(f, (2208, 2209), PLAN, 2)[0]["final"], base["final"])

    def test_limits(self):
        self.assertTrue(budget(80, 80, 80, False, 0, 0.001))
        for args in [
            (76, 76, 80, False, 0),
            (80, 80, 80, True, 0),
            (80, 80, 80, False, 3),
            (10, 80, 80, False, 0),
            (20, 20, 20, False, 0),
        ]:
            self.assertFalse(budget(*args, 0.001))

    def test_reentry_delay(self):
        f = synthetic()
        f.assets[0].lo[2208] = 10
        r = simulate(f, (2208, 2233), PLAN)[0]
        self.assertEqual(r["trades"], 3)


class EvidenceTests(unittest.TestCase):
    def test_incomplete(self):
        self.assertEqual(verdict(MOCK, NOW)["status"], "REVIEW")
        for name in MOCK:
            data = MOCK.copy()
            del data[name]
            self.assertEqual(verdict(data, NOW)["status"], "PASS", name)
        self.assertEqual(verdict(MOCK, NOW + 61)["status"], "PASS")

    def test_veto(self):
        for name, value in {
            "mint_revoked": False,
            "freeze_revoked": False,
            "dev_pct": 3.01,
            "top10_pct": 31,
            "linked_wallets": True,
            "lp_locked_pct": 94.9,
            "scans": [9980, 9990, 10000],
            "age_minutes": 19,
            "early_pct": 11,
            "smart_money_verified": False,
            "pool": 39999,
            "fdv": 900000,
            "tx_1h": 149,
            "volume_1h": 180001,
            "lp_change_1h_pct": 20,
            "inflated_volume": True,
            "organic": False,
            "event_48h": True,
            "threat_24h": "",
            "visible": True,
            "shared_funder": True,
            "stop_fraction": 0.18,
            "positions": 3,
            "day_loss": 0.05,
            "watch_seconds": 16,
            "equity": float("nan"),
            "cash": float("inf"),
        }.items():
            out = verdict({**MOCK, name: value}, NOW)
            self.assertEqual(out["status"], "PASS", name)
            self.assertEqual(sum(out["votes"].values()), 7, name)

    def test_loss_or_gap(self):
        self.assertEqual(watch(ENTRY, [Tick(15, 90, 100)], LEVELS), ("CLOSED", [(15, "STOP", 3)]))
        self.assertEqual(watch(ENTRY, [Tick(15, 101, 85)], LEVELS), ("CLOSED", [(15, "LP", 3)]))
        self.assertEqual(watch(ENTRY, [Tick(30, 80, 100)], LEVELS), ("UNKNOWN", []))

    def test_five_minutes(self):
        ticks = [Tick(i * 15, 110, 100) for i in range(1, 21)] + [Tick(315, 95, 100)]
        self.assertEqual(watch(ENTRY, ticks, LEVELS)[1][-1][1], "FIVE_MIN")

    def test_single_position_thirds(self):
        out = watch(ENTRY, [Tick(15, 124, 100), Tick(30, 145, 100), Tick(45, 161, 100)], LEVELS)
        self.assertEqual(out, ("CLOSED", [(15, "TARGET", 1), (30, "TARGET", 1), (45, "TARGET", 1)]))
        stopped = watch(ENTRY, [Tick(15, 125, 100), Tick(30, 85, 100)], LEVELS)
        self.assertEqual(stopped[1][-1], (30, "STOP", 2))

    def test_timeout_and_trail(self):
        ticks = [Tick(i * 15, 100, 100) for i in range(1, 5761)]
        self.assertEqual(watch(ENTRY, ticks, LEVELS)[1][-1][1], "TIME")
        ticks = [Tick(15, 160, 100), Tick(30, 120, 100)]
        self.assertEqual(watch(ENTRY, ticks, [0.2, 0.5, 1])[1][-1][1], "TRAIL")
