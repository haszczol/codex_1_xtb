"""Application entry points shared by desktop and CLI."""
from dataclasses import asdict
from datetime import timedelta
import json
from pathlib import Path

import pandas as pd
import psutil

from .backtest import correlation, research, simulate
from .broker import PaperBroker
from .indicators import features
from .instruments import eligible,parse_watchlist
from .market import FRAMES, SYMBOL, bar_time, gate, load, read_csv, store_bars
from .providers import alpha_daily, macro, publisher_news, summarize
from .risk import D, Limits
from .protection import seal,unseal
from .store import Store, utc
from .strategies import RULES, decide
from .xtb import XtbManual

MODES={'Paper Trading','Monitoring','XTB Manual'}

def json_value(value):
    return json.loads(json.dumps(value,default=str,allow_nan=False))

class Service:
    def __init__(self,path):
        self.store=Store(path)
        self.paper=PaperBroker(self.store)
        self.manual=XtbManual(self.store)

    def mode(self):
        with self.store.connect() as db:
            return self.store.get(db,'mode','Paper Trading')

    def preferences(self):
        with self.store.connect() as db:
            return self.store.get(db,'ui_preferences',{})

    def save_preferences(self,value):
        self.change('ui_preferences',value)
        return value

    def change(self,key,value):
        with self.store.connect(True) as db:
            self.store.put(db,key,value)
            self.store.audit(db,'configuration',{'key':key,'value':value})

    def set_mode(self,mode):
        if mode not in MODES:
            raise ValueError('Unsupported operating mode')
        with self.store.connect(True) as db:
            book=self.paper.load(db)
            book.pending.clear()
            self.store.put(db,'ledger',vars(book))
            self.store.put(db,'mode',mode)
            self.store.audit(db,'mode',{'value':mode})

    def set_stop(self,state):
        with self.store.connect(True) as db:
            book=self.paper.load(db)
            cancelled=list(book.pending) if state else []
            if state:
                book.pending.clear()
            self.store.put(db,'ledger',vars(book))
            self.store.put(db,'stop',bool(state))
            self.store.audit(db,'emergency_stop',dict(active=bool(state),cancelled=cancelled))

    def starting_cash(self,value):
        if not D(0)<D(value)<=D('1000000000'):
            raise ValueError('Invalid starting cash')
        with self.store.connect(True) as db:
            book=self.paper.load(db)
            if book.date:
                raise ValueError('Start a fresh database to change the capital after replay')
            book.cash=str(D(value))
            self.store.put(db,'ledger',vars(book))
            self.store.audit(db,'starting_cash',{'cash':book.cash})
        return {'starting_cash':book.cash}

    def import_bars(self,spec,path,quality='historical'):
        if quality not in {'historical','realtime'} or spec['source'] in {'Demo','Alpha Vantage'}:
            raise ValueError('Use your own source name for CSV imports')
        return {'imported':store_bars(self.store,spec['symbol'],spec['frame'],read_csv(path),
                                      spec['source'],quality),'quality':quality}

    def demo(self,path):
        return store_bars(self.store,'DEMO','1d',read_csv(path),'Demo','synthetic')

    def secret(self,key):
        import keyring
        backend=keyring.get_keyring()
        if backend.__class__.__module__!='keyring.backends.Windows':
            raise ValueError('Windows Credential Manager is required')
        backend.set_password('QuantDesk','AlphaVantage',key)
        return {'vault':'Windows Credential Manager'}

    def alpha(self,spec):
        import keyring
        backend=keyring.get_keyring()
        if backend.__class__.__module__!='keyring.backends.Windows':
            raise ValueError('Windows Credential Manager is required')
        key=backend.get_password('QuantDesk','AlphaVantage')
        if not key:
            raise ValueError('Store a key in Settings')
        with self.store.connect(True) as db:
            today=utc().date().isoformat()
            last,count=self.store.get(db,'alpha_quota',['',0])
            count=count if last==today else 0
            if count>=12:
                raise ValueError('Local daily request budget reached')
            self.store.put(db,'alpha_quota',[today,count+1])
        rows=alpha_daily(spec['symbol'],key)
        return {'imported':store_bars(self.store,spec['symbol'],'1d',rows,'Alpha Vantage','historical'),
                'source':'Alpha Vantage','frame':'1d'}

    def chart(self,spec):
        return load(self.store,spec['symbol'],spec['frame'],spec['source'])

    def registry(self):
        with self.store.connect() as db:
            return self.store.get(db,'instruments',{})

    def watchlist(self,path):
        records=parse_watchlist(path)
        self.change('instruments',records)
        return records

    def datasets(self,spec):
        registry=self.registry()
        selected=spec['watch'] or [key for key,item in registry.items() if item['enabled']] or [spec['symbol']]
        symbols=[key for key in dict.fromkeys(selected) if registry.get(key,{}).get('enabled',True)]
        if not symbols:
            raise ValueError('No enabled symbols selected')
        if len(symbols)>30:
            raise ValueError('Watchlist limit is 30 symbols')
        return {symbol:load(self.store,symbol,spec['frame'],spec['source']) for symbol in symbols}

    def decision(self,spec,bars,simulation=False):
        reason=gate(bars,spec['frame'],utc(),simulation)
        if reason:
            return None,None,reason
        indicators=features(bars)
        higher={'1m':'5m','5m':'15m','15m':'1h','30m':'4h','1h':'4h','4h':'1d','1d':'1w'}.get(spec['frame'])
        bullish=False
        if higher and 'Multi-timeframe' in spec['names']:
            auxiliary=load(self.store,spec['symbol'],higher,spec['source']).loc[:bars.index[-1]]
            if not gate(auxiliary,higher,utc(),simulation):
                other=features(auxiliary).iloc[-1]
                bullish=other.fast>other.slow
        result=decide(spec['names'],indicators,bars,{'intraday':FRAMES[spec['frame']]<86400,'higher_bullish':bullish})
        return result,indicators.iloc[-1],None

    def scan(self,spec):
        datasets=self.datasets(spec)
        registry=self.registry()
        opportunities=[]
        with self.store.connect(True) as db:
            mode=self.store.get(db,'mode','Paper Trading')
            for symbol,bars in datasets.items():
                info={'symbol':symbol,'status':'NO TRADE','strategies':spec['names']}
                if len(bars):
                    info.update(price=float(bars.c.iloc[-1]),timestamp=bars.index[-1].isoformat(),quality=bars.quality.iloc[-1])
                signal,x,reason=self.decision(spec|{'symbol':symbol},bars)
                if self.store.get(db,'stop',False):
                    reason='Emergency STOP is active'
                if not reason:
                    info.update(regime=x.regime,rationale=signal.rationale)
                    reason='No verified account sizing in this scan' if signal.buy else 'Entry conditions are inactive'
                    if signal.buy and mode=='XTB Manual':
                        try:
                            info['ticket']=self.manual_plan(db,spec|{'symbol':symbol,'sector':registry.get(symbol,{}).get('sector',spec['sector'])},bars,x,datasets)
                            info['status']='BUY'
                            reason='Manual review required'
                        except ValueError as exc:
                            reason=str(exc)
                    elif not signal.buy:
                        info['status']='HOLD'
                info['reason']=reason
                opportunities.append(info)
                self.store.audit(db,'scan',({k:v for k,v in info.items() if k!='ticket'}|
                                           {'protected_ticket':seal(json.dumps(info['ticket']))}) if 'ticket' in info else info)
        order={'BUY':0,'HOLD':1,'NO TRADE':2}
        return sorted(opportunities,key=lambda value:(order[value['status']],value['symbol']))

    def manual_plan(self,db,spec,bars,x,datasets):
        last=bars.iloc[-1]
        account=self.manual.snapshot_from(db)
        expiry=min(bars.index[-1]+timedelta(seconds=min(900,FRAMES[spec['frame']]*2)),
                   utc()+timedelta(minutes=2))
        if expiry<=utc():
            raise ValueError('Quote too old for manual instruction')
        if not spec['symbol'].endswith('.US'):
            raise ValueError('Use the reviewed USD stock mapping, e.g. TICKER.US')
        mapping=self.store.get(db,'manual_symbols',{})
        if mapping.get(spec['symbol'])!={'sector':spec['sector'],'source':spec['source']} or any(mapping.get(s,{}).get('sector')!=p['sector'] for s,p in account.get('positions',{}).items()):
            raise ValueError('Instrument and holding mappings must be reviewed in Settings')
        ticket=self.manual.validate(db,symbol=spec['symbol'],sector=spec['sector'],entry=D(last.ask),atr=D(x.atr),
                                     volume=D(last.v),spread=D(last.ask)-D(last.bid),
                                     correlated=correlation(spec['symbol'],datasets,account.get('positions',{}),bars.index[-1]))
        return ticket|dict(side='BUY',order_type='LIMIT',venue='XTB xStation manual',
                           max_entry=ticket['entry'],expires_utc=expiry.isoformat(),
                           invalidate='Expired quote, price above max entry, position or cash change, data gap, or STOP',
                           currency='USD',regime=x.regime)

    def approve_symbol(self,spec):
        if not SYMBOL.fullmatch(spec['symbol']) or not spec['symbol'].endswith('.US') or spec['source'] in {'Demo','Alpha Vantage'}:
            raise ValueError('Use a reviewed USD xStation cash-stock symbol and a licensed data source')
        with self.store.connect(True) as db:
            mapping=self.store.get(db,'manual_symbols',{})
            mapping[spec['symbol']]={'sector':spec['sector'],'source':spec['source']}
            self.store.put(db,'manual_symbols',mapping)
            self.store.audit(db,'manual_mapping',{'symbol':spec['symbol'],'sector':spec['sector']})
        return mapping

    def ticket(self,spec):
        bars=self.chart(spec)
        signal,x,reason=self.decision(spec,bars)
        if reason or not signal.buy:
            raise ValueError(reason or signal.rationale)
        datasets=self.datasets(spec)|{spec['symbol']:bars}
        with self.store.connect(True) as db:
            if self.store.get(db,'mode')!='XTB Manual':
                raise ValueError('Switch to XTB Manual mode')
            ticket=self.manual_plan(db,spec,bars,x,datasets)|{'rationale':signal.rationale}
            self.store.audit(db,'manual_ticket',{'protected':seal(json.dumps(ticket))})
        return ticket

    def replay(self,spec):
        datasets=self.datasets(spec)
        registry=self.registry()
        if any(not eligible(symbol,registry) for symbol in datasets):
            raise ValueError('Register instruments as USD stocks or ETFs before paper execution')
        events=[]
        with self.store.connect(True) as db:
            if self.store.get(db,'mode','Paper Trading')!='Paper Trading':
                raise ValueError('Paper mode required')
            book=self.paper.load(db)
            book.stopped=self.store.get(db,'stop',False)
            feed=[spec['source'],spec['frame'],sorted(datasets)]
            old=self.store.get(db,'paper_feed')
            if old and feed!=old:
                raise ValueError('The paper ledger is bound to its original source, timeframe and watchlist. Use a new database for a different replay.')
            if book.positions and not set(book.positions)<=datasets.keys():
                raise ValueError('Every held position needs a quote')
            valid={symbol:bars for symbol,bars in datasets.items()
                   if len(bars)>=60 and bars.quality.isin(['historical','synthetic','delayed']).all()}
            if len(valid)!=len(datasets):
                raise ValueError('Replay requires 60 historical or synthetic bars for each symbol')
            # Advance the portfolio clock one timestamp at a time.
            cursor=self.store.get(db,'paper_clock')
            next_times=[b.index[59] if not cursor else b.index[b.index>bar_time(cursor)][0]
                        for b in valid.values() if not cursor or (b.index>bar_time(cursor)).any()]
            if not next_times:
                return {'status':'Replay completed','equity':str(book.equity)}
            timestamp=min(next_times)
            flags=self.store.get(db,'paper_exit_flags',{})
            fills=len(book.fills)
            for symbol,bars in valid.items():
                if timestamp not in bars.index:
                    continue
                past=bars.loc[:timestamp].iloc[:-1]
                previous=past.index[-1] if len(past) else timestamp
                bar=bars.loc[timestamp].copy()
                bar['v']=past.v.iloc[-1] if len(past) else 0
                book.step(symbol,timestamp,bar,flags.get(symbol,False),
                          correlation(symbol,valid,book.positions,previous),defer_mark=True)
            for symbol,bars in valid.items():
                if timestamp in bars.index:
                    book.mark(symbol,bars.loc[timestamp,'c'])
            for symbol,bars in valid.items():
                if timestamp not in bars.index:
                    continue
                history=bars.loc[:timestamp]
                signal,x,reason=self.decision(spec|{'symbol':symbol},history,True)
                event={'symbol':symbol,'timestamp':timestamp.isoformat(),'quality':bars.loc[timestamp,'quality']}
                if signal:
                    flags[symbol]=signal.exit
                    event['rationale']=signal.rationale
                    if signal.buy:
                        try:
                            entry=D(history.c.iloc[-1])
                            order=book.validate(symbol,registry.get(symbol,{}).get('sector',spec['sector']),entry,D(x.atr),D(history.v.iloc[-1]),
                                                entry*D(book.cost),correlated=correlation(symbol,valid,book.positions,timestamp))
                            event['queued']=book.queue(f'{symbol}:{timestamp}:auto',order,timestamp)
                        except ValueError as exc:
                            event['reason']=str(exc)
                else:
                    event['reason']=reason
                self.store.audit(db,'paper_signal',event)
                events.append(event)
            self.store.put(db,'ledger',vars(book))
            self.store.put(db,'paper_clock',timestamp.isoformat())
            self.store.put(db,'paper_feed',feed)
            self.store.put(db,'paper_exit_flags',flags)
            db.execute('INSERT OR REPLACE INTO equity VALUES (?,?)',(timestamp.isoformat(),str(book.equity)))
            new_fills=book.fills[fills:]
            for fill in new_fills:
                self.store.audit(db,'paper_fill',fill)
        return {'timestamp':timestamp.isoformat(),'equity':str(book.equity),'events':events,'fills':new_fills}

    def paper_exit(self,spec):
        with self.store.connect(True) as db:
            if self.store.get(db,'mode','Paper Trading')!='Paper Trading':
                raise ValueError('Paper mode required')
            book=self.paper.load(db)
            symbol=spec['symbol']
            if symbol not in book.positions:
                raise ValueError('No simulated position for this symbol')
            book.positions[symbol]['exit']=True
            self.store.put(db,'ledger',vars(book))
            self.store.audit(db,'paper_exit_request',{'symbol':symbol})
        return {'scheduled_exit':symbol}

    def configure_risk(self,path):
        if Path(path).stat().st_size>4096:
            raise ValueError('Risk configuration exceeds 4 KiB')
        raw=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        defaults=asdict(Limits())
        if set(raw)-set(defaults):
            raise ValueError('Unknown risk parameter')
        values={}
        for key,value in raw.items():
            n=D(value)
            if key=='positions':
                if n!=int(n):
                    raise ValueError('Maximum positions must be an integer')
            if not (0<n<=defaults[key] if key!='reward' else defaults[key]<=n<=10):
                raise ValueError(f'{key} must tighten the simulation default')
            values[key]=str(n)
        with self.store.connect(True) as db:
            book=self.paper.load(db)
            book.limits=values
            book.pending.clear()
            self.store.put(db,'ledger',vars(book))
            self.store.put(db,'risk_limits',values)
            self.store.audit(db,'risk_config',values)
        return asdict(book.risk_limits())

    def paper_cancel(self,order_id):
        return {'cancelled':self.paper.cancel(order_id)}

    def paper_order(self,spec,limit):
        bars=self.chart(spec)
        registry=self.registry()
        if not eligible(spec['symbol'],registry):
            raise ValueError('Symbol is not eligible for cash paper execution')
        datasets=self.datasets(spec)|{spec['symbol']:bars}
        with self.store.connect(True) as db:
            if self.store.get(db,'mode','Paper Trading')!='Paper Trading':
                raise ValueError('Paper mode required')
            clock=self.store.get(db,'paper_clock')
            if not clock or spec['symbol'] not in self.store.get(db,'paper_feed')[2]:
                raise ValueError('Start the replay with this symbol on the watchlist')
            if [spec['source'],spec['frame']]!=self.store.get(db,'paper_feed')[:2]:
                raise ValueError('Use the active paper source and timeframe')
            bars=bars.loc[:bar_time(clock)]
            candle=bars.iloc[-1]
            limit=D(limit) if limit else None
            if limit is not None and limit<=0:
                raise ValueError('Invalid limit price')
            entry=limit or D(candle.c)
            book=self.paper.load(db)
            book.stopped=self.store.get(db,'stop',False)
            ticket=book.validate(spec['symbol'],registry.get(spec['symbol'],{}).get('sector',spec['sector']),entry,D(features(bars).atr.iloc[-1]),D(candle.v),
                                 entry*D(book.cost),correlated=correlation(spec['symbol'],datasets,book.positions,bar_time(clock)))
            order_id=f"{spec['symbol']}:{clock}:user"
            queued=book.queue(order_id,ticket,bar_time(clock),limit,validity=5 if limit else 1)
            self.store.put(db,'ledger',vars(book))
            self.store.audit(db,'user_paper_order',dict(id=order_id,queued=queued,ticket=ticket))
        return {'id':order_id,'queued':queued,'ticket':ticket}

    def snapshot(self,path):
        return self.manual.synchronize(path)

    def xtb(self,path):
        return self.manual.history(path)

    def backtest(self,spec,walk,configuration=None):
        datasets=self.datasets(spec)
        if any(len(b)<60 for b in datasets.values()):
            raise ValueError('Each backtest instrument requires 60 or more bars')
        with self.store.connect() as db:
            capital=self.paper.load(db).cash if not self.store.get(db,'paper_clock') else '100000'
        assumptions=dict(sectors={key:item['sector'] for key,item in self.registry().items()},periods_per_year=max(1,252*23400//FRAMES[spec['frame']]) if FRAMES[spec['frame']]<86400 else (52 if spec['frame']=='1w' else 252))
        higher={'1m':'5m','5m':'15m','15m':'1h','30m':'4h','1h':'4h','4h':'1d','1d':'1w'}.get(spec['frame'])
        if 'Multi-timeframe' in spec['names'] and higher:
            assumptions['higher_timeframes']={key:load(self.store,key,higher,spec['source']) for key in datasets}
        if configuration:
            path=Path(configuration)
            if path.stat().st_size>1024**2:
                raise ValueError('Backtest configuration exceeds 1 MiB')
            options=json.loads(path.read_text(encoding='utf-8-sig'))
            allowed={'commission_bps','spread_bps','slippage_bps','currency_conversion_bps',
                     'financing_per_day','latency','corporate_actions','liquidity','periods_per_year','capital'}
            if set(options)-allowed:
                raise ValueError('Unknown backtest setting')
            keys=('commission_bps','spread_bps','slippage_bps','currency_conversion_bps')
            costs=[D(options.get(k,0)) for k in keys]
            if any(x<0 or x>1000 for x in costs):
                raise ValueError('Invalid cost assumption')
            if any(k in options for k in keys):
                assumptions['cost']=(costs[0]+costs[1]/2+costs[2]+costs[3])/10000
            for key in ('financing_per_day','latency','corporate_actions','liquidity','periods_per_year'):
                if key in options:
                    assumptions[key]=options[key]
            capital=options.get('capital',capital)
        result=research(datasets,spec['names'],capital,**assumptions) if walk else simulate(datasets,spec['names'],capital,**assumptions)
        if not walk:
            result['equity_points']=len(result.pop('equity'))
        with self.store.connect(True) as db:
            self.store.audit(db,'research',dict(spec=spec,walk_forward=walk,assumptions={k:v for k,v in assumptions.items() if k!='higher_timeframes'},result=result))
        return result

    def train(self,spec,suite="baseline"):
        from .ml import evaluate
        import hashlib
        from importlib.metadata import version
        bars=self.chart(spec)
        report=evaluate(bars,suite=suite)
        data_digest=hashlib.sha256(bars.to_csv().encode()).hexdigest()
        dependencies=['scikit-learn']+({'xgboost':['xgboost'],'deep':['torch']}.get(suite,[]))
        versions={}
        from importlib.metadata import PackageNotFoundError
        for package in dependencies:
            try:
                versions[package]=version(package)
            except PackageNotFoundError:
                if package!='xgboost':
                    raise
                versions[package]=version('xgboost-cpu')
        report['dataset_sha256']=data_digest
        report['dependencies']=versions
        report['version_id']=hashlib.sha256(json.dumps([spec,suite,data_digest,versions],sort_keys=True,default=str).encode()).hexdigest()[:20]
        with self.store.connect(True) as db:
            self.store.audit(db,'model_research',{'spec':spec,'report':report,'deployment':'research-only'})
        return report

    def news(self,use_model):
        import os
        feed=publisher_news()
        if use_model and feed['items']:
            feed['local_analysis']=summarize(feed['items'],os.getenv('QUANTDESK_OLLAMA_MODEL','qwen2.5:7b'))
        self.change('recent_news',feed)
        return feed

    def macro(self,series):
        result=macro(series)
        with self.store.connect(True) as db:
            saved=self.store.get(db,'macro',{})
            saved[series]=result
            self.store.put(db,'macro',saved)
            self.store.audit(db,'macro_refresh',{'series':series,'observations':len(result['observations'])})
        return result

    def calendar(self,path):
        events=[]
        for row in read_csv(path):
            event={key:row[key] for key in ('title','source','url','importance')}
            event['timestamp']=bar_time(row['timestamp']).isoformat()
            events.append(event)
        self.change('calendar',sorted(events,key=lambda x:x['timestamp']))
        return self.view('Economic Calendar')

    def backup(self,path):
        self.store.backup(path)
        return {'backup':str(Path(path))}

    @staticmethod
    def gpu():
        import shutil
        import subprocess
        executable=shutil.which('nvidia-smi')
        if not executable:
            return None
        try:
            return subprocess.run([executable,'--query-gpu=name,utilization.gpu,memory.used,memory.total',
                                   '--format=csv,noheader'],capture_output=True,text=True,timeout=3,
                                  check=True).stdout.strip()
        except (OSError,subprocess.SubprocessError):
            return None

    @staticmethod
    def audit_payload(value):
        raw=json.loads(value)
        if 'protected' in raw:
            return json.loads(unseal(raw['protected']))
        if 'protected_ticket' in raw:
            raw['ticket']=json.loads(unseal(raw.pop('protected_ticket')))
        return raw

    def view(self,page):
        with self.store.connect() as db:
            stop=self.store.get(db,'stop',False)
            book=self.paper.load(db)
            mode=self.store.get(db,'mode','Paper Trading')
            equity=db.execute('SELECT ts,value FROM equity ORDER BY ts').fetchall()
            account=self.manual.snapshot_from(db) if mode=='XTB Manual' else self.paper.account()
            if page=='Dashboard':
                calendar=self.store.get(db,'calendar',[])
                month=equity[-1]['ts'][:7] if equity else ''
                monthly=next((D(x['value']) for x in equity if x['ts'][:7]==month),book.equity)
                return {'mode':mode,'paper_equity':str(book.equity),'STOP':stop,
                        'paper_day_pnl':str(book.equity-D(book.daily)) if book.date else '0',
                        'paper_month_change_from_first_mark':str(book.equity-monthly),
                        'equity_curve':[float(x['value']) for x in equity],
                        'upcoming_events':[x for x in calendar if bar_time(x['timestamp'])>=utc()][:8],
                        'paper_positions':len(book.positions),'provider':'Local store / historical research',
                        'risk':{'max_drawdown':str(book.risk_limits().drawdown),'peak':book.peak},
                        'latest_signals':[json.loads(r[0]) for r in db.execute("SELECT payload FROM audit WHERE kind IN ('scan','paper_signal') ORDER BY id DESC LIMIT 5")]}
            if page=='Open Positions':
                return account.get('positions',{})
            if page=='Portfolio':
                return {k:v for k,v in account.items() if k!='fills'}
            if page=='Paper Trading':
                return {'cash':book.cash,'equity':str(book.equity),'pending':book.pending,
                        'last_fills':book.fills[-20:],'clock':self.store.get(db,'paper_clock')}
            if page=='Transaction History':
                return {'paper':book.fills[-200:],'xtb_report_rows':[json.loads(unseal(r[0])) for r in db.execute('SELECT payload FROM xtb LIMIT 200')]}
            if page=='Risk Management':
                return {'STOP':stop,'limits':asdict(book.risk_limits()),'paper_peak':book.peak,'paper_daily_baseline':book.daily,
                        'paper_weekly_baseline':book.weekly,'leverage':False}
            if page=='Strategy Manager':
                return {'registered':list(RULES),'combination':'Any entry, with exit veto'}
            if page=='System Health':
                return {'sqlite':db.execute('PRAGMA quick_check').fetchone()[0],'cpu_percent':psutil.cpu_percent(),
                        'ram_percent':psutil.virtual_memory().percent,'nvidia_gpu':self.gpu(),
                        'sources':[dict(r) for r in db.execute('SELECT source,quality,MAX(ts) as newest FROM bars GROUP BY source,quality')]}
            if page=='Financial News':
                return self.store.get(db,'recent_news',{'items':[]})
            if page=='Economic Calendar':
                return {'events':self.store.get(db,'calendar',[]),'macro_research':self.store.get(db,'macro',{})}
            if page=='Trading Signals':
                return [{'time':r[0],**self.audit_payload(r[1])} for r in db.execute("SELECT ts,payload FROM audit WHERE kind IN ('scan','paper_signal','manual_ticket') ORDER BY id DESC LIMIT 50")]
            return {'mode':mode,'database':str(self.store.path)}
