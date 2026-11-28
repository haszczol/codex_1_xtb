"""Broker protocol and deterministic long-only cash simulator."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from .risk import D, Limits, plan

class BrokerAdapter(ABC):
    @abstractmethod
    def account(self): ...

    def market_data(self, *args):
        raise NotImplementedError('Use the market data adapter')

    def positions(self):
        return self.account()['positions']

    def synchronize(self, *args):
        raise NotImplementedError('Snapshot synchronization unavailable')

    def history(self, *args):
        raise NotImplementedError('History import unavailable')

    def validate(self, *args, **kwargs):
        raise NotImplementedError('Order validation unavailable')

    def execute(self, *args, **kwargs):
        raise NotImplementedError('Order routing unavailable')

    def modify(self, *args, **kwargs):
        raise NotImplementedError('Modification unavailable')

    def cancel(self, *args, **kwargs):
        raise NotImplementedError('Cancellation unavailable')

@dataclass
class Ledger:
    cash: str = '100000'
    positions: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)
    fills: list = field(default_factory=list)
    seen: list = field(default_factory=list)
    peak: str = '0'
    daily: str = '0'
    weekly: str = '0'
    date: str = ''
    week: str = ''
    cost: str = '.001'
    stopped: bool = False
    limits: dict = field(default_factory=dict)

    @property
    def equity(self):
        return D(self.cash)+sum(D(p['mark'])*D(p['qty']) for p in self.positions.values())

    def initialize(self, timestamp):
        date = timestamp.date().isoformat()
        week = str(timestamp.date().isocalendar()[:2])
        equity = self.equity
        if self.date!=date:
            self.date,self.daily=date,str(equity)
        if self.week!=week:
            self.week,self.weekly=week,str(equity)
        self.peak=str(max(D(self.peak),equity))

    def risk_limits(self):
        return Limits(**{k:int(v) if k=='positions' else D(v) for k,v in self.limits.items()})

    def validate(self, symbol, sector, entry, atr, volume, spread, **kwargs):
        return plan(cash=D(self.cash),equity=self.equity,daily=D(self.daily),weekly=D(self.weekly),
                    peak=D(self.peak),positions=self.positions,stop_enabled=self.stopped,
                    symbol=symbol,sector=sector,entry=entry,atr=atr,volume=volume,spread=spread,limits=self.risk_limits(),**kwargs)

    def queue(self, order_id, ticket, ts, limit=None, latency=1, validity=1):
        if self.stopped:
            raise ValueError('Emergency STOP is active')
        if order_id in self.seen:
            return False
        if any(o['symbol']==ticket['symbol'] for o in self.pending.values()):
            return False
        self.seen.append(order_id)
        self.pending[order_id] = ticket | {'ts':ts.isoformat(),'limit':str(limit) if limit else None, 'latency':latency,'validity':validity}
        return True

    def cancel(self, order_id):
        return self.pending.pop(order_id, None) is not None

    def sell(self, symbol, price, ts, reason, volume):
        p = self.positions[symbol]
        qty = min(D(p['qty']), (volume*self.risk_limits().max_participation)//1)
        if qty <= 0:
            return
        price *= (1-D(self.cost))
        proceeds = qty*price
        self.cash=str(D(self.cash)+proceeds)
        self.fills.append(dict(ts=ts.isoformat(),symbol=symbol,side='SELL',price=str(price),
                               qty=str(qty),pnl=str(proceeds-qty*D(p['entry'])),reason=reason,regime=p.get('regime')))
        if qty==D(p['qty']):
            del self.positions[symbol]
        else:
            p['qty']=str(D(p['qty'])-qty)
            p['exit']=True

    def step(self, symbol, ts, bar, exit_next=False, correlated=False, defer_mark=False):
        self.initialize(ts)
        o,h,l,c,v=(D(bar[col]) for col in 'ohlcv')
        existing = self.positions.get(symbol)
        if existing:
            stop,target=D(existing['stop']),D(existing['target'])
            if exit_next or existing.get('exit'):
                self.sell(symbol,o,ts,'strategy exit',v)
            elif l<=stop:
                self.sell(symbol,min(o,stop),ts,'stop',v)
            elif h>=target:
                self.sell(symbol,target,ts,'target',v)
        for key,order in list(self.pending.items()):
            if order['symbol']!=symbol or datetime.fromisoformat(order['ts'])>=ts:
                continue
            latency=order.get('latency',1)
            if latency>1:
                order['latency']=latency-1
                continue
            limit = D(order['limit']) if order['limit'] else None
            anchor=o
            entry=anchor*(1+D(self.cost))
            if limit is not None and entry>limit:
                validity=order.get('validity',1)-1
                if validity>0:
                    order['validity']=validity
                else:
                    del self.pending[key]
                continue
            del self.pending[key]
            original, stop = D(order['entry']), D(order['stop'])
            if o <= stop or o>=D(order['target']):
                continue
            try:
                adjusted=self.validate(symbol,order['sector'],entry,(original-stop)/2,v,
                                       entry-anchor,correlated=correlated,stop_override=stop,
                                       target_override=max(D(order['target']),entry+(entry-stop)*self.risk_limits().reward),trail=order['trail'] is not None)
            except ValueError:
                continue
            qty=min(D(adjusted['qty']),D(order['qty']))
            self.cash=str(D(self.cash)-qty*entry)
            self.positions[symbol]=adjusted | {'qty':str(qty),'mark':str(entry),'regime':order.get('regime')}
            self.fills.append(dict(ts=ts.isoformat(),symbol=symbol,side='BUY',price=str(entry),
                                   qty=str(qty),reason=key))
            if l<=D(adjusted['stop']):
                self.sell(symbol,min(o,D(adjusted['stop'])),ts,'entry-bar stop',v)
        if not defer_mark:
            self.mark(symbol,c)

    def mark(self,symbol,c):
        c=D(c)
        if symbol in self.positions:
            p=self.positions[symbol]
            p['mark']=str(c)
            if p['trail']:
                p['stop']=str(max(D(p['stop']),c-D(p['trail'])))
        self.peak=str(max(D(self.peak),self.equity))

class PaperBroker(BrokerAdapter):
    def __init__(self, store, capital='100000'):
        self.store,self.capital=store,capital

    def load(self, db):
        return Ledger(**self.store.get(db,'ledger',{'cash':self.capital}))

    def account(self):
        with self.store.connect() as db:
            ledger=self.load(db)
            return {'cash':ledger.cash,'equity':str(ledger.equity),'positions':ledger.positions,
                    'pending':ledger.pending,'fills':ledger.fills}

    def validate(self, *args, **kwargs):
        with self.store.connect() as db:
            book=self.load(db)
            book.stopped=self.store.get(db,'stop',False)
            return book.validate(*args,**kwargs)

    def cancel(self, order_id):
        with self.store.connect(True) as db:
            book=self.load(db)
            if book.cancel(order_id):
                self.store.put(db,'ledger',vars(book))
                self.store.audit(db,'paper_cancel',{'id':order_id})
                return True
            return False
