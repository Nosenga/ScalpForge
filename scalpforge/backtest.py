"""
Candle backtest with the broker's real spread.

MT5 candles are BID prices, with each candle's spread in points. So:
- BUY  fills at the next open + spread (the ask); its stop and target are hit
  when the BID (the candle) reaches them.
- SELL fills at the next open (the bid); its stop and target are hit when the
  ASK (candle + that candle's spread) reaches them.
- If one candle touches both stop and target, the stop counts (pessimistic).
- If a candle opens beyond the stop (a gap), the fill is that open, not the stop.
- After max_hold candles the trade is closed at that candle's close.
- One trade at a time per strategy; signals while in a trade are ignored
  (allow_overlap=True simulates every signal on its own, for ML labels).
- spread_mult > 1 makes every spread wider, to stress-test costs (the
  filter still sees the recorded spread, as the live bot would).
- Spread filter: skip a signal when the signal candle's spread is more than
  max_spread_frac of the stop distance (what the live risk guard also checks).

Costs added 2026-12-18 (all default to off, so old calls behave the same):
- spread_factor: MT5 stores the LOWEST spread of each candle; fills pay about
  this many times more (measured per symbol by scalpforge.costs).
- slip: price distance charged against the trade on every MARKET fill (entry,
  stop-out, time exit). Take-profits are limit orders: no slippage.
- swap_long / swap_short + roll: price distance per rollover held (negative =
  cost) times roll[k], the number of swap days charged at the start of candle k.
- first_signal: ignore signals before this index (keeps the warm-up candles of
  a held-out slice, which belong to the tuning period, out of the result).

Results are in R: profit divided by the money risked (entry to stop).
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class Trade:
    i_entry: int
    i_exit: int
    side: int
    r: float
    reason: str
    i_signal: int = -1


def run(df: pd.DataFrame, sig: pd.DataFrame, point: float, max_hold: int = 60,
        max_spread_frac: float = 1.0, spread_mult: float = 1.0, commission_r: float = 0.0,
        allow_overlap: bool = False, spread_factor: float = 1.0, slip: float = 0.0,
        swap_long: float = 0.0, swap_short: float = 0.0, roll=None, first_signal: int = 0):
    o = df["open"].to_numpy(float)
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)
    raw_spr = df["spread"].to_numpy(float) * point * spread_factor     # what you would really be quoted
    spr = raw_spr * spread_mult
    roll_c = np.concatenate([[0.0], np.cumsum(roll)]) if roll is not None else None
    s = sig["signal"].to_numpy()
    sl_d = sig["sl"].to_numpy(float)
    tp_d = sig["tp"].to_numpy(float)
    n = len(df)

    trades = []
    idx = np.flatnonzero(s != 0)
    busy_until = -1
    for i in idx:
        if (i <= busy_until and not allow_overlap) or i + 1 >= n or i < first_signal:
            continue
        sd, td = sl_d[i], tp_d[i]
        if not (sd > 0) or not np.isfinite(td) or td <= 0:
            continue
        if raw_spr[i] > max_spread_frac * sd:      # the filter sees the quoted spread

            continue
        side = int(s[i])
        e = i + 1
        end = min(n, e + max_hold)
        if side == 1:
            entry = o[e] + spr[e] + slip
            stop, target = entry - sd, entry + td
            hit_sl = l[e:end] <= stop
            hit_tp = h[e:end] >= target
        else:
            entry = o[e] - slip
            stop, target = entry + sd, entry - td
            ask_h = h[e:end] + spr[e:end]
            ask_l = l[e:end] + spr[e:end]
            hit_sl = ask_h >= stop
            hit_tp = ask_l <= target
        any_hit = hit_sl | hit_tp
        if any_hit.any():
            k = int(np.argmax(any_hit))
            j = e + k
            if hit_sl[k]:
                # gap through the stop: fill at the open (worse), else at the stop
                if side == 1:
                    px = (min(stop, o[j]) if k > 0 else stop) - slip
                else:
                    px = (max(stop, o[j] + spr[j]) if k > 0 else stop) + slip
                reason = "sl"
            else:
                px, reason = target, "tp"
        else:
            j = end - 1
            px = c[j] - slip if side == 1 else c[j] + spr[j] + slip
            reason = "time"
        pnl = (px - entry) * side
        if roll_c is not None:                        # rollovers between entry (candle e) and exit (candle j)
            days = roll_c[j + 1] - roll_c[e + 1]
            pnl += days * (swap_long if side == 1 else swap_short)
        trades.append(Trade(i + 1, j, side, pnl / sd - commission_r, reason, int(i)))
        busy_until = j
    return trades


def run_pending(df: pd.DataFrame, sig: pd.DataFrame, point: float, order: str, offset, expiry: int = 6,
                max_hold: int = 60, max_spread_frac: float = 1.0, spread_mult: float = 1.0,
                spread_factor: float = 1.0, slip: float = 0.0, swap_long: float = 0.0, swap_short: float = 0.0,
                roll=None, first_signal: int = 0, optimistic: bool = False):
    """Same signals as run(), but entered with a pending order instead of at market.

    order: "limit" (buy limit below / sell limit above the price) or "stop" (buy stop above / sell stop below).
    offset: price distance from the quote at the open after the signal (array, one per candle).
    The order is cancelled after `expiry` candles; while it waits, new signals are ignored (one per job, as live).
    Fills: buys trigger on the ask, sells on the bid. Limits fill at their price (better on a gap), stops at their
    price plus slippage (worse on a gap). Stop loss and target keep the signal's distances from the fill.
    Inside the fill candle the order of events is unknown. Worst case (default): the stop loss counts if touched,
    a limit order's target does not. optimistic=True: a stop order's SL inside its fill candle is ignored.
    Returns (trades, orders placed).
    """
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    raw_spr = df["spread"].to_numpy(float) * point * spread_factor
    spr = raw_spr * spread_mult
    roll_c = np.concatenate([[0.0], np.cumsum(roll)]) if roll is not None else None
    s, sl_d, tp_d = sig["signal"].to_numpy(), sig["sl"].to_numpy(float), sig["tp"].to_numpy(float)
    offset = np.asarray(offset, float)
    n, trades, placed, busy_until = len(df), [], 0, -1
    for i in np.flatnonzero(s != 0):
        if i <= busy_until or i + 1 >= n or i < first_signal:
            continue
        sd, td, off = sl_d[i], tp_d[i], offset[i]
        if not (sd > 0) or not np.isfinite(td) or td <= 0 or not (off > 0) or raw_spr[i] > max_spread_frac * sd:
            continue
        side, e = int(s[i]), i + 1
        last = min(n, e + expiry)
        placed += 1
        ds = spr[e:last] if side == 1 else 0.0              # buys fill on the ask, sells on the bid
        oo, hh, ll = o[e:last] + ds, h[e:last] + ds, l[e:last] + ds
        up = (side == 1) == (order == "stop")               # does the order sit above the price?
        price = oo[0] + off if up else oo[0] - off
        hit = hh >= price if up else ll <= price
        if not hit.any():
            busy_until = last - 1
            continue
        k = int(np.argmax(hit))
        f = e + k
        fill = max(price, oo[k]) if up else min(price, oo[k])
        entry = fill + side * slip if order == "stop" else fill
        stop, target = entry - side * sd, entry + side * td
        end = min(n, f + max_hold)
        x = 0.0 if side == 1 else spr[f:end]                # closing side: bid for buys, ask for sells
        xo, xh, xl, xc = o[f:end] + x, h[f:end] + x, l[f:end] + x, c[f:end] + x
        hit_sl = xl <= stop if side == 1 else xh >= stop
        hit_tp = xh >= target if side == 1 else xl <= target
        if order == "limit":
            hit_tp[0] = False
        elif optimistic:
            hit_sl[0] = False
        any_hit = hit_sl | hit_tp
        if any_hit.any():
            m = int(np.argmax(any_hit))
            if hit_sl[m]:
                px = stop if m == 0 else (min(stop, xo[m]) if side == 1 else max(stop, xo[m]))
                px, reason = px - side * slip, "sl"
            else:
                px, reason = target, "tp"
        else:
            m = end - f - 1
            px, reason = xc[m] - side * slip, "time"
        j = f + m
        pnl = (px - entry) * side
        if roll_c is not None:
            pnl += (roll_c[j + 1] - roll_c[f + 1]) * (swap_long if side == 1 else swap_short)
        trades.append(Trade(f, j, side, pnl / sd, reason, int(i)))
        busy_until = j
    return trades, placed


def stats(trades, df: pd.DataFrame = None) -> dict:
    if not trades:
        return {"trades": 0, "win_pct": 0.0, "total_r": 0.0, "avg_r": 0.0, "pf": 0.0, "t": 0.0,
                "max_dd_r": 0.0, "buy_r": 0.0, "sell_r": 0.0}
    r = np.array([t.r for t in trades])
    wins, losses = r[r > 0].sum(), -r[r < 0].sum()
    eq = np.cumsum(r)
    dd = float(np.max(np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq)) if len(eq) else 0.0
    sd = r.std(ddof=1) if len(r) > 1 else 0.0
    return {
        "trades": int(len(r)),
        "win_pct": round(float((r > 0).mean() * 100), 1),
        "total_r": round(float(r.sum()), 1),
        "avg_r": round(float(r.mean()), 3),
        "pf": round(float(wins / losses), 2) if losses > 0 else float("inf"),
        "t": round(float(r.mean() / (sd / np.sqrt(len(r)))), 2) if sd > 0 else 0.0,
        "max_dd_r": round(dd, 1),
        "buy_r": round(float(sum(t.r for t in trades if t.side == 1)), 1),
        "sell_r": round(float(sum(t.r for t in trades if t.side == -1)), 1),
    }
