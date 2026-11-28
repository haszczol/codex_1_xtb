import unittest
from datetime import datetime, timedelta, timezone
from quantdesk.broker import Ledger
from quantdesk.risk import D

class BrokerTest(unittest.TestCase):
    def test_next_bar_duplicate_and_gap(self):
        day=datetime(2023,1,1,tzinfo=timezone.utc)
        b=Ledger(cost='0')
        b.initialize(day)
        ticket=b.validate('XYZ','Tech',D(100),D(2),D(10000),D(0))
        self.assertTrue(b.queue('x',ticket,day))
        self.assertFalse(b.queue('x',ticket,day))
        b.step('XYZ',day,dict(o=100,h=101,l=99,c=100,v=10000))
        self.assertFalse(b.positions)
        b.step('XYZ',day+timedelta(days=1),dict(o=100,h=101,l=99,c=100,v=10000))
        self.assertTrue(b.positions)
        b.step('XYZ',day+timedelta(days=2),dict(o=90,h=110,l=88,c=105,v=10000))
        self.assertEqual(b.fills[-1]['price'],'90')
        self.assertEqual(b.fills[-1]['reason'],'stop')
