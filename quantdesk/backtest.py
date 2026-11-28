"""Shared simulator with chronological, next-bar execution."""
from collections import defaultdict
from datetime import timedelta
import numpy as np
import pandas as pd

from .broker import Ledger
from .indicators import features
from .risk import D
from .strategies import decide

def correlation(symbol, bars, positions, ts):
    primary = bars[symbol].loc[:ts,'c'].tail(61).pct_change()
    for other in positions:
        if other == symbol:
            continue
        if other not in bars:
            return True
        secondary=bars[other].loc[:ts,'c'].tail(61).pct_change()
        aligned=pd.concat([primary,secondary],axis=1).dropna()
        if len(aligned)<30 or not abs(aligned.corr().iloc[0,1])<.85:
            return True
    return False

def simulate(datasets, names, capital=100000, cost=.001, start=None, end=None,
             sectors=None, liquidity=.01, periods_per_year=252, indicator_options=None, latency=1,
             financing_per_day=0, corporate_actions=None, higher_timeframes=None):
    cost, liquidity = D(cost), D(liquidity)
    if (D(capital)<=0 or not 0<=cost<1 or not 0<liquidity<=1 or not isinstance(periods_per_year,int)
            or periods_per_year<=0 or not isinstance(latency,int) or latency<1 or D(financing_per_day)<0):
        raise ValueError('Invalid simulation assumptions')
    indicators={key:features(bars,**(indicator_options or {})) for key,bars in datasets.items()}
    events=defaultdict(list)
    for symbol,bars in datasets.items():
        for i,t in enumerate(bars.index):
            if (start is None or t>=start) and (end is None or t<end):
                events[t].append((symbol,i))
    extra={symbol:features(bars) for symbol,bars in (higher_timeframes or {}).items() if len(bars)}
    action_map=defaultdict(list)
    for event in corporate_actions or []:
        symbol=event['symbol']
        timestamp=pd.Timestamp(event['timestamp'])
        if symbol not in datasets or timestamp not in datasets[symbol].index:
            raise ValueError('Corporate actions require an exact bar timestamp and symbol')
        action_map[symbol,timestamp].append(event)
    book=Ledger(cash=str(capital),cost=str(cost))
    trace,exposure,exit_flags=[],0,{}
    prior=None
    for ts, entries in sorted(events.items()):
        if prior is not None and financing_per_day:
            days=(ts.date()-prior.date()).days
            if days:
                cost_basis=sum(D(p['qty'])*D(p['mark']) for p in book.positions.values())
                book.cash=str(D(book.cash)-cost_basis*D(financing_per_day)*days)
        prior=ts
        for symbol,i in sorted(entries):
            bar=datasets[symbol].iloc[i].copy()
            for action in action_map[symbol,ts]:
                apply_action(book,symbol,action,ts)
            preceding_volume=datasets[symbol].v.iloc[i-1] if i else 0
            bar['v']=float(D(preceding_volume)*liquidity/D('.01'))
            book.step(symbol,ts,bar,exit_flags.get(symbol,False),
                      correlation(symbol,datasets,book.positions,ts-timedelta(microseconds=1)),
                      defer_mark=True)
        for symbol,i in entries:
            book.mark(symbol,datasets[symbol].c.iloc[i])
        for symbol,i in sorted(entries):
            if i<59:
                continue
            bars=datasets[symbol].iloc[:i+1]
            x=indicators[symbol].iloc[:i+1]
            higher=extra[symbol].loc[:ts] if symbol in extra else None
            bullish=higher is not None and len(higher)>=60 and higher.fast.iloc[-1]>higher.slow.iloc[-1]
            decision=decide(names,x,bars,{'intraday':periods_per_year>252,'higher_bullish':bullish})
            exit_flags[symbol]=decision.exit
            if decision.buy:
                try:
                    bar=bars.iloc[-1]
                    entry=D(bar.c)
                    spread=entry*cost if pd.isna(bar.ask) else D(bar.ask)-D(bar.bid)
                    ticket=book.validate(symbol,(sectors or {}).get(symbol,'Unclassified'),
                                         entry,D(x.atr.iloc[-1]),D(bar.v)*liquidity/D('.01'),spread,
                                         correlated=correlation(symbol,datasets,book.positions,ts))
                    book.queue(f'{symbol}:{ts}',ticket|{'regime':x.regime.iloc[-1]},ts,latency=latency)
                except ValueError:
                    continue
        exposure+=bool(book.positions)
        trace.append((ts,float(book.equity)))
    metrics=statistics(trace,book.fills,capital,exposure,periods_per_year)
    regime=defaultdict(list)
    for fill in book.fills:
        if fill['side']=='SELL':
            regime[fill.get('regime') or 'unknown'].append(D(fill['pnl']))
    return dict(metrics=metrics, equity=trace, fills=book.fills, open_positions=book.positions,
                regime_results={key:{'realized_exits':len(pnl),'net_pnl':str(sum(pnl))}
                                for key,pnl in regime.items()})

def apply_action(book,symbol,action,ts):
    position=book.positions.get(symbol)
    for key in [key for key,order in book.pending.items() if order['symbol']==symbol]:
        book.cancel(key)
    factor=D(action.get('split',1))
    dividend=D(action.get('dividend',0))
    if factor<=0 or dividend<0:
        raise ValueError('Invalid corporate action')
    if position:
        credit=D(position['qty'])*dividend
        book.cash=str(D(book.cash)+credit)
        position['qty']=str(D(position['qty'])*factor)
        for key in ('mark','entry','stop','target','trail'):
            if position.get(key) is not None:
                position[key]=str(D(position[key])/factor)
        book.fills.append(dict(ts=ts.isoformat(),symbol=symbol,side='ACTION',
                               dividend_credit=str(credit),split=str(factor)))

def statistics(trace, fills, capital, exposure, periods_per_year):
    values=np.array([float(capital)]+[p[1] for p in trace])
    ret=float(values[-1]/values[0]-1)
    dd=float(np.max(1-values/np.maximum.accumulate(values)))
    returns=np.diff(values)/values[:-1]
    profit=np.array([float(f['pnl']) for f in fills if f['side']=='SELL'])
    negative=profit[profit<0]
    n=len(returns)
    annual=float((1+ret)**(periods_per_year/n)-1) if n else 0
    downside=np.sqrt(np.mean(np.minimum(returns,0)**2)) if n else 0
    streak=longest=0
    for pnl in profit:
        streak=streak+1 if pnl<0 else 0
        longest=max(longest,streak)
    elapsed=(trace[-1][0]-trace[0][0]).total_seconds()/31557600 if n>1 else 0
    return dict(total_return=ret,annualized_return=annual,cagr=float((1+ret)**(1/elapsed)-1) if elapsed else None,
                net_profit=float(values[-1]-values[0]),win_rate=float((profit>0).mean()) if profit.size else None,
                profit_factor=float(profit[profit>0].sum()/-negative.sum()) if negative.size else None,
                sharpe=float(returns.mean()/returns.std()*np.sqrt(periods_per_year)) if n and returns.std() else None,
                sortino=float(returns.mean()/downside*np.sqrt(periods_per_year)) if downside else None,
                calmar=annual/dd if dd else None,max_drawdown=dd,recovery=ret/dd if dd else None,
                expectancy=float(profit.mean()) if profit.size else None,
                average_win=float(profit[profit>0].mean()) if (profit>0).any() else None,
                average_loss=float(negative.mean()) if negative.size else None,
                consecutive_losses=longest,exposure=exposure/n if n else 0,realized_exits=int(profit.size))

def research(datasets,names,capital=100000,**assumptions):
    times=sorted(set().union(*(set(b.index) for b in datasets.values())))
    if len(times)<150:
        raise ValueError('Research requires at least 150 distinct timestamps')
    results=[]
    stress_assumptions=assumptions|dict(cost=max(float(assumptions.get('cost',0)),.004),liquidity=.002,latency=max(int(assumptions.get('latency',1)),2))
    fast_slow=[(8,20),(12,26),(18,40)]
    for train_end,test_end in [(int(len(times)*.6),int(len(times)*.8)),(int(len(times)*.8),len(times))]:
        boundary=times[train_end]
        end=times[test_end] if test_end<len(times) else None
        sensitivity={}
        for fast,slow in fast_slow:
            run=simulate(datasets,names,capital,end=boundary,indicator_options={'fast':fast,'slow':slow},**assumptions)
            sensitivity[fast,slow]=run['metrics']
        eligible=[key for key,m in sensitivity.items() if m['realized_exits']>=3]
        chosen=max(eligible,key=lambda pair:(sensitivity[pair]['sharpe'] or -100)-3*sensitivity[pair]['max_drawdown']) if eligible else (12,26)
        opts=dict(zip(('fast','slow'),chosen))
        test=simulate(datasets,names,capital,start=boundary,end=end,indicator_options=opts,**assumptions)
        stress=simulate(datasets,names,capital,start=boundary,end=end,indicator_options=opts,**stress_assumptions)
        pnl=[float(f['pnl']) for f in test['fills'] if 'pnl' in f]
        rng=np.random.default_rng(42)
        benchmark={}
        for name,bars in datasets.items():
            close=bars.loc[(bars.index>=boundary)&((bars.index<end) if end is not None else True),'c']
            if len(close)>1:
                benchmark[name]=float(close.iloc[-1]/close.iloc[0]-1)
        results.append(dict(test_start=boundary.isoformat(),train={str(k):v for k,v in sensitivity.items()},
                            chosen=chosen,out_of_sample=test['metrics'],stress=stress['metrics'],
                            benchmark_price_return=benchmark,regime_results=test['regime_results'],
                            bootstrap_net_pnl_5_50_95=np.quantile(rng.choice(pnl,(1000,len(pnl))).sum(axis=1),[.05,.5,.95]).tolist() if pnl else None))
    return results
