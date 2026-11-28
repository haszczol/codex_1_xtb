from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import Workbook
from quantdesk.service import Service
from quantdesk.store import utc

ROOT=Path(__file__).resolve().parent.parent
SPEC=dict(symbol='DEMO',source='Demo',frame='1d',watch=['DEMO'],sector='Demo',names=['Trend following'])

class IntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.path=self.root/'local.sqlite'
        self.service=Service(self.path)
        self.service.demo(ROOT/'examples'/'synthetic_daily.csv')

    def test_replay_restart_stop_and_historical_gate(self):
        self.assertEqual(self.service.mode(),'Paper Trading')
        self.assertEqual(self.service.scan(SPEC)[0]['status'],'NO TRADE')
        self.service.starting_cash('120000')
        for _ in range(35):
            first=self.service.replay(SPEC)
        self.service.set_stop(True)
        restarted=Service(self.path)
        self.assertFalse(restarted.view('Paper Trading')['pending'])
        second=restarted.replay(SPEC)
        self.assertLess(first['timestamp'],second['timestamp'])
        self.assertTrue(restarted.view('Risk Management')['STOP'])
        self.assertNotIn('BUY',[row['side'] for row in second['fills']])
        with self.assertRaises(ValueError):
            restarted.ticket(SPEC)
        restarted.set_stop(False)
        self.assertFalse(restarted.view('Risk Management')['STOP'])

    def test_backtest_and_no_routing(self):
        result=self.service.backtest(SPEC,False)
        self.assertGreater(result['equity_points'],600)
        self.assertGreater(len(result['fills']),0)
        with self.assertRaises(NotImplementedError):
            self.service.manual.execute({'symbol':'EXAMPLE.US'})
        with self.assertRaises(NotImplementedError):
            self.service.manual.cancel('x')

    def test_xlsx_and_snapshot_reconciliation(self):
        workbook=Workbook()
        workbook.active.title='Closed Positions'
        workbook.active.append(['Position','Symbol','Profit'])
        workbook.active.append(['10001','ABC.US',1.25])
        path=self.root/'export.xlsx'
        workbook.save(path)
        self.assertEqual(self.service.xtb(path)['new_report_rows'],2)
        self.assertEqual(self.service.xtb(path)['new_report_rows'],0)
        snapshot=self.root/'account.json'
        data=dict(timestamp=utc().isoformat(),currency='USD',pending_orders_reviewed=True,cash='1000',equity='1100',
                  daily='1100',weekly='1100',peak='1120',positions={
                      'ABC.US':dict(qty='2',mark='50',sector='Tech',leveraged=False,currency='USD')})
        snapshot.write_text(json.dumps(data))
        self.assertTrue(self.service.snapshot(snapshot)['verified'])
        data['timestamp']=(utc()-timedelta(hours=1)).isoformat()
        snapshot.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.service.snapshot(snapshot)


    def test_manual_ticket_requires_fresh_data_and_stop_clear(self):
        import csv
        now=utc()
        spec=SPEC|dict(symbol='ABC.US',watch=['ABC.US'],source='Reviewed',frame='1m',sector='Tech')
        csv_path=self.root/'reviewed.csv'
        columns='timestamp open high low close volume bid ask'.split()
        with csv_path.open('w',newline='') as file:
            writer=csv.writer(file)
            writer.writerow(columns)
            for i in range(80):
                c=100+i*.1
                writer.writerow([(now-timedelta(minutes=79-i,seconds=20)).isoformat(),
                                 c-.05,c+.2,c-.2,c,20000,c-.02,c+.02])
        self.service.import_bars(spec,csv_path,'realtime')
        self.service.approve_symbol(spec)
        self.service.set_mode('XTB Manual')
        snapshot=self.root/'account.json'
        snapshot.write_text(json.dumps(dict(timestamp=now.isoformat(),currency='USD',pending_orders_reviewed=True,cash='10000',
                                            equity='10000',daily='10000',weekly='10000',peak='10000',positions={})))
        self.service.snapshot(snapshot)
        ticket=self.service.ticket(spec)
        self.assertEqual(ticket['side'],'BUY')
        self.assertEqual(ticket['order_type'],'LIMIT')
        self.assertEqual(self.service.scan(spec)[0]['status'],'BUY')
        self.service.set_stop(True)
        self.assertEqual(self.service.scan(spec)[0]['status'],'NO TRADE')
        with self.assertRaises(ValueError):
            self.service.ticket(spec)
