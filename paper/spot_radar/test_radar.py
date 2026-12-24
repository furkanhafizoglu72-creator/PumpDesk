import unittest
from radar import simulate, D

class PaperTest(unittest.TestCase):
    def run_case(self, moves, minimum="5"):
        filters = [{"filterType":"LOT_SIZE","minQty":"0.001","maxQty":"1000","stepSize":"0.001"},
                   {"filterType":"NOTIONAL","minNotional":minimum,"maxNotional":"100000"}]
        rules = {k:{"filters":filters} for k in ("BTC","ETH","SOL")}
        samples = [(t,{k:[price,price+.01,5,5] for k in rules}) for t,price in moves]
        return simulate(samples,rules)

    def test_entry_needs_confirmation(self):
        self.assertFalse(self.run_case([(0,100),(60,101)])["orders"])

    def test_expired(self):
        self.assertFalse(self.run_case([(0,100),(60,101),(74,101)])["orders"])

    def test_minimum(self):
        self.assertFalse(self.run_case([(0,100),(60,101),(65,101)],"21")["orders"])

    def test_cap_and_cost(self):
        result=self.run_case([(0,100),(60,101),(65,101),(185,101)])
        self.assertEqual(len(result["orders"]),4)
        for order in result["orders"][:2]:
            self.assertLessEqual(order["cash"],20)
            for field in ("fee","slip","half_spread"):
                self.assertGreater(order[field],0)
        self.assertLess(result["equity"],50)
        self.assertEqual(result["equity"],50+sum(o.get("net",0) for o in result["orders"]))

    def test_exit(self):
        for price,reason in [(99,"stop"),(103,"hedef")]:
            result=self.run_case([(0,100),(60,101),(65,101),(68,price)])
            sales=[o for o in result["orders"] if o["side"]=="SAT"]
            self.assertEqual([o["reason"] for o in sales],[reason,reason])
            self.assertTrue(all(o["symbol"] not in result["open"] for o in sales))
