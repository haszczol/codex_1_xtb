"""Offline xStation report import and independently reviewed account snapshots."""
from datetime import timedelta
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook

from .broker import BrokerAdapter, Ledger
from .market import SYMBOL, bar_time
from .risk import D
from .protection import seal,unseal
from .store import utc

class XtbManual(BrokerAdapter):
    def __init__(self,store):
        self.store=store

    def account(self):
        with self.store.connect() as db:
            return self.snapshot_from(db)

    def snapshot_from(self,db):
        raw=self.store.get(db,'xtb_snapshot')
        if raw is None:
            return {'positions':{},'verified':False}
        return json.loads(unseal(raw)) if isinstance(raw,str) else raw

    def synchronize(self,path):
        if Path(path).stat().st_size>1024**2:
            raise ValueError('Snapshot exceeds 1 MiB')
        data=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        stamp=bar_time(data['timestamp'])
        if not timedelta(0)<=utc()-stamp<=timedelta(minutes=15):
            raise ValueError('Snapshot must reflect a review within the last 15 minutes')
        values={key:str(D(data[key])) for key in ('cash','equity','daily','weekly','peak')}
        if any(D(values[key])<=0 for key in ('equity','daily','weekly','peak')) or D(values['cash'])<0:
            raise ValueError('Invalid cash or equity reference values')
        positions={}
        for symbol,p in data['positions'].items():
            if not SYMBOL.fullmatch(symbol) or not str(p['sector']).strip():
                raise ValueError('Invalid position symbol or sector')
            if p.get('leveraged') is not False or p['currency']!=data['currency']:
                raise ValueError('Only base-currency, unleveraged holdings are supported')
            qty,mark=D(p['qty']),D(p['mark'])
            if qty<=0 or mark<=0:
                raise ValueError('Invalid position amount or mark')
            positions[symbol]=dict(qty=str(qty),mark=str(mark),sector=str(p['sector']))
        if abs(D(values['equity'])-D(values['cash'])-sum(D(p['qty'])*D(p['mark']) for p in positions.values()))>D('.01'):
            raise ValueError('Equity must reconcile with cash and position marks')
        if data.get('pending_orders_reviewed') is not True:
            raise ValueError('Review pending xStation orders before synchronizing this snapshot')
        if data['currency']!='USD':
            raise ValueError('Manual planning currently supports USD accounts and instruments')
        snapshot=values|dict(positions=positions,timestamp=stamp.isoformat(),currency=data['currency'],verified=True)
        with self.store.connect(True) as db:
            self.store.put(db,'xtb_snapshot',seal(json.dumps(snapshot)))
            self.store.audit(db,'xtb_snapshot',{'timestamp':snapshot['timestamp'],'positions':list(positions)})
        return snapshot

    def history(self,path):
        path=Path(path)
        if path.stat().st_size>20*1024**2 or path.suffix.lower()!='.xlsx':
            raise ValueError('Select an XLSX report under 20 MiB')
        with ZipFile(path) as archive:
            if sum(x.file_size for x in archive.infolist())>80*1024**2:
                raise ValueError('Expanded workbook exceeds 80 MiB')
        workbook=load_workbook(path,read_only=True,data_only=True,keep_links=False)
        imported=0
        try:
            with self.store.connect(True) as db:
                for sheet in workbook:
                    for row in sheet.iter_rows(values_only=True,max_col=min(100,sheet.max_column or 100)):
                        if not any(v is not None for v in row):
                            continue
                        content=json.dumps({'sheet':sheet.title,'cells':row},default=str,ensure_ascii=False)
                        digest=hashlib.sha256(content.encode()).hexdigest()
                        imported+=db.execute("INSERT OR IGNORE INTO xtb VALUES (?,?)",(digest,seal(content))).rowcount
                self.store.audit(db,'xtb_import',{'new_report_rows':imported})
        finally:
            workbook.close()
        return {'new_report_rows':imported}

    def validate(self,db,**kwargs):
        account=self.snapshot_from(db)
        if not account.get('verified') or not timedelta(0)<=utc()-bar_time(account['timestamp'])<=timedelta(minutes=15):
            raise ValueError('A recently reconciled xStation snapshot is required')
        book=Ledger(cash=account['cash'],positions=account['positions'],
                    peak=account['peak'],daily=account['daily'],weekly=account['weekly'],
                    stopped=self.store.get(db,'stop',False),limits=self.store.get(db,'risk_limits',{}))
        return book.validate(**kwargs)
