"""Pure strategy functions, extensible by registering a callable."""
from dataclasses import dataclass
from typing import Callable

@dataclass(frozen=True)
class Decision:
    buy: bool
    exit: bool
    rationale: str

Rule = Callable
RULES: dict[str, Rule] = {}

def register(name):
    def add(rule):
        RULES[name] = rule
        return rule
    return add

@register('Trend following')
def trend(x,p,b,context):
    return x.fast>x.slow and x.adx>22, x.fast<x.slow, 'EMA alignment and ADX above 22'

@register('Momentum')
def momentum(x,p,b,context):
    return 57<x.rsi<75 and x.macd>x.macd_signal, x.rsi<46, 'RSI and MACD momentum'

@register('Mean reversion')
def reversion(x,p,b,context):
    return p.rsi<32<x.rsi and x.regime=='sideways', b.c>=x.sma, 'RSI recovery in a sideways market'

@register('Breakout')
def breakout(x,p,b,context):
    return x.breakout and x.relative_volume>1.3, b.c<x.support, 'Close above prior resistance on elevated volume'

@register('Pullback')
def pullback(x,p,b,context):
    return x.fast>x.slow and p.rsi<45<x.rsi, b.c<x.slow, 'RSI recovery above the slower trend'

@register('Swing')
def swing(x,p,b,context):
    return x.engulfing and x.rsi<55 and b.c>x.fib618, b.c>=x.upper, 'Bullish engulfing above the rolling retracement'

@register('Intraday')
def intraday(x,p,b,context):
    return context.get('intraday') and b.c>x.vwap and x.relative_volume>1.2, b.c<x.vwap, 'Intraday close above rolling VWAP'

@register('Multi-timeframe')
def multiple(x,p,b,context):
    return context.get('higher_bullish', False) and x.fast>x.slow, x.fast<x.slow, 'Both completed timeframes agree'

@register('Volatility')
def volatility(x,p,b,context):
    return x.regime=='high volatility' and x.breakout, b.c<x.fast, 'Resistance break in a high-volatility regime'

@register('Regime selection')
def regime(x,p,b,context):
    rule = {'bullish':trend,'sideways':reversion,'high volatility':volatility}.get(x.regime)
    return rule(x,p,b,context) if rule else (False, True, f'Inactive in {x.regime}')

@register('ML classification')
def model(x,p,b,context):
    probability = context.get('probability')
    return probability is not None and probability>=.65, probability is not None and probability<.40, 'Requires a reviewed, calibrated up probability'

def decide(names, indicators, bars, context=None):
    x,p = indicators.iloc[-1], indicators.iloc[-2]
    if len(bars)<60 or not x.atr>0:
        return Decision(False,False,'Insufficient history or zero ATR')
    buy, exits, explanations = [], [], []
    for name in names:
        enter, leave, reason = RULES[name](x,p,bars.iloc[-1],context or {})
        buy.append(bool(enter))
        exits.append(bool(leave))
        explanations.append(f"{name} {'BUY' if enter else 'inactive'} ({reason})")
    return Decision(any(buy) and not any(exits),any(exits), ' | '.join(explanations))
