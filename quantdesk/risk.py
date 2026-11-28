"""Decimal sizing with fail-closed portfolio checks."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN

def D(value):
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('Amounts must be finite')
    return result

@dataclass(frozen=True)
class Limits:
    trade: Decimal = D('.005')
    daily: Decimal = D('.02')
    weekly: Decimal = D('.04')
    drawdown: Decimal = D('.08')
    positions: int = 5
    instrument: Decimal = D('.20')
    sector: Decimal = D('.35')
    reward: Decimal = D('2')
    max_spread: Decimal = D('.01')
    max_participation: Decimal = D('.01')

def plan(*, cash, equity, daily, weekly, peak, positions, stop_enabled,
         symbol, sector, entry, atr, volume, spread, limits=Limits(), correlated=False,
         stop_override=None, target_override=None, trail=True):
    if stop_enabled or correlated:
        raise ValueError('Emergency STOP or correlation limit')
    if min(equity,daily,weekly,peak,cash,entry,atr,volume)<=0:
        raise ValueError('Unverified portfolio, quote or liquidity')
    if any(equity <= base*(1-limit) for base,limit in
           [(daily,limits.daily),(weekly,limits.weekly),(peak,limits.drawdown)]):
        raise ValueError('Loss circuit breaker')
    if len(positions)>=limits.positions or symbol in positions:
        raise ValueError('Position limit or duplicate exposure')
    if not D(0)<=spread/entry<=limits.max_spread:
        raise ValueError('Spread limit')
    stop = entry-2*atr if stop_override is None else stop_override
    loss = entry-stop
    target = entry+loss*limits.reward if target_override is None else target_override
    if not 0 < stop < entry < target or (target-entry)/loss < limits.reward:
        raise ValueError('Invalid stop or risk/reward')
    sector_used = sum(D(p['qty'])*D(p['mark']) for p in positions.values() if p['sector']==sector)
    fee_buffer = entry*D('.005')
    qty = min(equity*limits.trade/(loss+fee_buffer), cash/(entry+fee_buffer),
              equity*limits.instrument/entry,(equity*limits.sector-sector_used)/entry,
              volume*limits.max_participation).to_integral_value(rounding=ROUND_DOWN)
    if qty<1:
        raise ValueError('Size below one share')
    return dict(symbol=symbol,sector=sector,entry=str(entry),stop=str(stop),
                target=str(target),qty=str(qty),loss=str(qty*(loss+fee_buffer)),
                reward=str((target-entry)/loss),trail=str(loss) if trail else None)
