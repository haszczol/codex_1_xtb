"""Causal technical features. Input bars must be ordered by close time."""
import numpy as np
import pandas as pd

def features(bars, fast=12, slow=26, period=14):
    if not 2 <= fast < slow <= 200 or not 2 <= period <= 100:
        raise ValueError("Invalid indicator periods")
    o,h,l,c,v = (bars[col] for col in 'ohlcv')
    out = pd.DataFrame(index=bars.index)
    out['return'] = c.pct_change()
    out['sma'] = c.rolling(slow).mean()
    out['fast'] = c.ewm(span=fast, min_periods=fast, adjust=False).mean()
    out['slow'] = c.ewm(span=slow, min_periods=slow, adjust=False).mean()
    out['macd'] = out.fast - out.slow
    out['macd_signal'] = out.macd.ewm(span=9, adjust=False).mean()
    delta = c.diff()
    smooth = lambda x: x.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    up, down = smooth(delta.clip(lower=0)), smooth(-delta.clip(upper=0))
    out['rsi'] = 100 * up.div(up+down).where((up+down) != 0, .5)
    sd = c.rolling(slow).std()
    out['upper'], out['lower'] = out.sma+2*sd, out.sma-2*sd
    true_range = pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1)
    out['atr'] = smooth(true_range)
    hi, lo = h.diff(), -l.diff()
    plus = smooth(hi.where((hi>lo)&(hi>0), 0))
    minus = smooth(lo.where((lo>hi)&(lo>0), 0))
    out['adx'] = smooth(100*(plus-minus).abs()/(plus+minus).replace(0,np.nan))
    highest, lowest = h.rolling(period).max(), l.rolling(period).min()
    out['stoch'] = 100*(c-lowest)/(highest-lowest).replace(0,np.nan)
    out['vwap'] = (((h+l+c)/3*v).rolling(slow).sum()/v.rolling(slow).sum().replace(0,np.nan))
    out['obv'] = (np.sign(delta).fillna(0)*v).cumsum()
    out['support'], out['resistance'] = lowest.shift(), highest.shift()
    out['fib618'] = highest-.618*(highest-lowest)
    out['volatility'] = out['return'].rolling(period).std()
    out['relative_volume'] = v/v.rolling(period).mean().replace(0,np.nan)
    out['breakout'] = c>out.resistance
    out['engulfing'] = (c>o)&(c.shift()<o.shift())&(o<=c.shift())&(c>=o.shift())
    out['structure'] = np.select([out.resistance>out.resistance.shift(period),
                                  out.support<out.support.shift(period)], ['higher highs','lower lows'], default='range')
    out['regime'] = np.select([out.volatility>out.volatility.rolling(slow).median()*1.5,
                               out.engulfing & (out.rsi<45),
                               (out.fast>out.slow)&(out.adx>22),
                               (out.fast<out.slow)&(out.adx>22),
                               out.volatility<out.volatility.rolling(slow).median()*.7],
                              ['high volatility','potential reversal','bullish','bearish','low volatility'],
                              default='sideways')
    return out
