"""Watchlist metadata and execution eligibility."""
from .market import SYMBOL, read_csv

CATEGORIES={'Stock','ETF','Forex','Index','Commodity','Gold','Silver','CFD'}
CASH={'Stock','ETF'}

def parse_watchlist(path):
    records={}
    for row in read_csv(path):
        symbol=row['symbol'].strip().upper()
        enabled=row['enabled'].strip().lower()
        if not SYMBOL.fullmatch(symbol) or symbol in records or row['category'] not in CATEGORIES:
            raise ValueError('Invalid or repeated symbol or category')
        if enabled not in {'true','false'} or any(not row[k].strip() for k in ('sector','exchange','currency')):
            raise ValueError('Exchange, currency, sector and enabled flag are required')
        records[symbol]={key:row[key].strip() for key in ('category','exchange','currency','sector')}
        records[symbol]['enabled']=enabled=='true'
    return records

def eligible(symbol, registry):
    item=registry.get(symbol)
    return bool(symbol=='DEMO' or item and item['category'] in CASH and item['currency']=='USD')
