from pathlib import Path
import unittest
import numpy as np
import pandas as pd
from quantdesk.ml import evaluate

class MLTest(unittest.TestCase):
    def test_walk_forward(self):
        rng=np.random.default_rng(77)
        c=100+np.cumsum(rng.normal(0,.8,500))
        bars=pd.DataFrame(dict(o=c,h=c+1,l=c-1,c=c,v=rng.uniform(1000,2000,500)),
                          index=pd.date_range('2022-01-01',periods=500,tz='UTC'))
        result=evaluate(bars)
        for fold in result['folds']:
            self.assertLess(fold['train_end'],fold['calibration_end'])
            self.assertLess(fold['calibration_end'],fold['test_start'])
            self.assertIn('ensemble',fold['scores'])
