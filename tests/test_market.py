from datetime import datetime, timezone
import unittest
import pandas as pd
from quantdesk.market import gate, bar_time
from quantdesk.indicators import features

class MarketTest(unittest.TestCase):
    def test_causal_features_and_provenance(self):
        idx = pd.date_range('2022-01-01',periods=90,tz='UTC')
        bars = pd.DataFrame(dict(o=100,h=102,l=99,c=range(100,190),v=500,quality='synthetic'),index=idx)
        pd.testing.assert_frame_equal(features(bars.iloc[:70]),features(bars).iloc[:70])
        self.assertIsNone(gate(bars,'1d',datetime.now(timezone.utc),True))
        self.assertIsNotNone(gate(bars,'1d',datetime.now(timezone.utc)))
        with self.assertRaises(ValueError):
            bar_time('2022-01-01')
