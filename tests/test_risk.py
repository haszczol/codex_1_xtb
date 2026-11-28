import unittest
from quantdesk.risk import D, plan
from quantdesk.strategies import RULES

class RiskTest(unittest.TestCase):
    def test_size_and_circuit_breaker(self):
        args=dict(cash=D(10000),equity=D(10000),daily=D(10000),weekly=D(10000),peak=D(10000),
                  positions={},stop_enabled=False,symbol='ABC',sector='Tech',entry=D(100),atr=D(2),
                  volume=D(10000),spread=D('.1'))
        ticket=plan(**args)
        self.assertLessEqual(D(ticket['loss']),50)
        self.assertEqual(D(ticket['reward']),2)
        for patch in [dict(stop_enabled=True),dict(equity=D(9700)),dict(correlated=True)]:
            with self.assertRaises(ValueError):
                plan(**(args|patch))
        self.assertEqual(len(RULES),11)
