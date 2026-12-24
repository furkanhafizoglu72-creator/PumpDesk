import json
import unittest

from evaluate_locked import choice
from select_rule import HERE
from test_desk import synthetic

from engine import Portfolio, Position, Rule, distance, opportunities, sell_signal, ticket


class TestResearch(unittest.TestCase):
    def test_lock(self):
        self.assertEqual(choice().name, "30d-recapture-balanced")
        self.assertEqual(len(json.loads((HERE / "lock.json").read_text())["trials"]), 18)

    def test_reject(self):
        r = json.loads((HERE / "outcome.json").read_text())["fresh"]
        self.assertFalse(all(r["checks"].values()))
        self.assertEqual([r["wins"], r["trades"]], [13, 33])
        self.assertEqual([r["prior"]["wins"], r["prior"]["trades"]], [18, 28])
        self.assertEqual(len(r["prior_audit"]["exits_under_10"]), 2)

    def test_signal_uses_closed_only(self):
        data = synthetic()
        s = data.assets[0]
        plan = Rule(30, "momentum", "balanced")
        i = 1000
        before = opportunities(data, i, plan)
        self.assertTrue(before)
        s.hi[i] = 10000
        s.cl[i] = 1
        s.vol[i] = 0
        self.assertEqual(opportunities(data, i, plan), before)
        self.assertEqual(distance(s, i, plan), before[0][-1])

    def test_ambiguity_gap(self):
        data = synthetic()
        s = data.assets[0]
        p = Position(0, 0, 100, 1, 100, 95, 106, 5)
        s.hi[0], s.lo[0] = 109, 89
        self.assertEqual(sell_signal(p, s, 0, 1), (95, "stop"))
        s.op[0] = 90
        self.assertEqual(sell_signal(p, s, 0, 1), (90, "gap"))

    def test_stops(self):
        s = synthetic().assets[0]
        book = Portfolio(choice(), 1)
        self.assertIsNone(ticket(0, s, 1000, 0.05, 80, 80, 1.44, book))  # thin volume
        s.vol[999] = 10000
        self.assertIsNone(ticket(0, s, 1000, 0.05, 80, 80, 0.2, book))
        p = ticket(0, s, 1000, 0.05, 80, 80, 1.44, book)
        self.assertLessEqual(p.cost, 20.0)
        self.assertLessEqual(p.cost - p.stop * p.qty * book.sell, 0.72)
        self.assertGreaterEqual(p.stop * p.qty * (1 - book.slip), 10.0)

    def test_dd_freeze(self):
        book = Portfolio(Rule(30, "momentum", "balanced"), 1)
        book.dd = 0.10
        book.scan(synthetic(), 1000)
        self.assertFalse(book.positions)

    def test_no_retroactive_trail(self):
        p = Position(0, 0, 100, 1, 100, 95, 110, 5)
        p.tighten(103)
        self.assertEqual(p.stop, 95)
        p.tighten(105)
        self.assertEqual(p.stop, 101.5)
        p.tighten(100)
        self.assertEqual(p.stop, 101.5)
