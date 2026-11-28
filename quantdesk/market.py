"""Validated, provenance-aware bar storage."""
import csv
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import re

import pandas as pd

FRAMES = {'1m': 60, '5m': 300, '15m': 900, '30m': 1800, '1h': 3600,
          '4h': 14400, '1d': 86400, '1w': 604800}
SYMBOL = re.compile(r'[A-Z0-9][A-Z0-9.=_/-]{0,31}')

def bar_time(value):
    result = datetime.fromisoformat(str(value))
    if result.tzinfo is None:
        raise ValueError("Bar timestamps must include their UTC offset")
    return result.astimezone(timezone.utc)

def read_csv(path):
    if Path(path).stat().st_size > 64 * 1024**2:
        raise ValueError("CSV is larger than 64 MiB")
    with open(path, encoding='utf-8-sig', newline='') as file:
        return list(csv.DictReader(file))

def store_bars(store, symbol, frame, rows, source='CSV', quality='historical'):
    if not SYMBOL.fullmatch(symbol) or frame not in FRAMES:
        raise ValueError("Invalid symbol or timeframe")
    if quality not in {'historical', 'synthetic', 'delayed', 'realtime'}:
        raise ValueError("Unknown data quality")
    converted = []
    seen = set()
    for row in rows:
        timestamp = bar_time(row['timestamp']).isoformat()
        if timestamp in seen:
            raise ValueError(f"Duplicate bar at {timestamp}")
        seen.add(timestamp)
        o, h, l, c, v = (float(row[key]) for key in ('open', 'high', 'low', 'close', 'volume'))
        if not all(math.isfinite(x) for x in [o,h,l,c,v]) or not (0 < l <= min(o,c) <= max(o,c) <= h and v >= 0):
            raise ValueError(f"Invalid OHLCV at {timestamp}")
        bid, ask = (float(row[key]) if row.get(key) else None for key in ('bid', 'ask'))
        if (bid is None) != (ask is None) or (bid is not None and not 0 < bid <= ask < math.inf):
            raise ValueError(f"Invalid spread at {timestamp}")
        converted.append((symbol,frame,timestamp,source,quality,o,h,l,c,v,bid,ask))
    if not converted:
        raise ValueError("No bars in dataset")
    with store.connect(True) as db:
        feed=store.get(db,'paper_feed')
        clock=store.get(db,'paper_clock')
        if feed and clock and feed[:2]==[source,frame] and symbol in feed[2]:
            for item in converted:
                if item[2]>clock:
                    continue
                existing=db.execute('SELECT * FROM bars WHERE symbol=? AND frame=? AND ts=? AND source=?',item[:4]).fetchone()
                if existing is None or tuple(existing)!=item:
                    raise ValueError('This import would revise completed paper replay data')
        db.executemany("INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", converted)
        store.audit(db, 'market_import', dict(symbol=symbol, frame=frame, source=source, quality=quality, count=len(converted)))
    return len(converted)

def load(store, symbol, frame, source):
    with store.connect() as db:
        bars = pd.read_sql_query(
            'SELECT ts,o,h,l,c,v,bid,ask,quality FROM bars WHERE symbol=? AND frame=? AND source=? ORDER BY ts',
            db, params=(symbol,frame,source))
    bars.index = pd.to_datetime(bars.pop('ts'), utc=True)
    return bars

def gate(bars, frame, now, simulation=False):
    if len(bars) < 60:
        return 'Need 60 complete bars'
    recent = bars.tail(60)
    if simulation and recent.quality.isin(['historical','synthetic','delayed']).all():
        return None
    if not recent.quality.eq('realtime').all():
        return 'Historical, delayed or unverified source'
    interval = timedelta(seconds=FRAMES[frame])
    age = now - bars.index[-1]
    if not timedelta(0) <= age <= 2 * interval:
        return 'Future timestamp or stale quote'
    if (recent.index.to_series().diff().dropna() != interval).any():
        return 'Missing bars or session gap'
    if recent[['bid','ask']].isna().any().any():
        return 'Executable spread unavailable'
    return None
