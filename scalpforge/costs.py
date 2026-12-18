"""
Trading costs the candle backtest leaves out, measured on the broker (HFM demo).

    python -m scalpforge.costs          # needs MT5 open; places NO orders

Writes reports/cost_model.json with, per symbol:
- spread_factor: MT5 candles store the LOWEST spread seen in the candle (checked:
  it equals the tick minimum in 99-100% of candles). Real fills pay the spread of
  the moment, so the backtest multiplies the candle spread by
  mean(tick spread at the candle's first tick) / candle spread, from recent ticks.
- slip: the live bot acts up to POLL_SECONDS after a candle closes, so a market
  fill can be at a different price than the candle open. Measured as the median
  absolute move of the mid price in the first 5 seconds of each 1-minute candle,
  and charged AGAINST the trade on every market fill (entry, stop-out, time exit).
  Take-profit orders are limit orders and get no slippage.
- swap_long / swap_short: price distance charged (negative) or paid (positive)
  per rollover held, from MT5's symbol swap settings; triple on swap_3day.
- Commission: none on this account (58 ScalpForge deals, all with commission 0).
"""

import json
import os
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from .config import REPORTS_DIR, Settings

PATH = os.path.join(REPORTS_DIR, "cost_model.json")
MAIN = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD"]
# indices, index futures and commodities offered by the HFM demo (our name -> broker name)
EXTRA = {"USA100": "USA100", "USA30": "USA30", "USA500": "USA500", "GER40": "GER40", "HK50": "HK50",
         "UK100": "UK100", "JPN225": "JPN225", "AUS200": "AUS200", "US100.F": "US100.F", "US30.F": "US30.F",
         "US500.F": "US500.F", "GER40.F": "GER40.F", "USOIL": "USOIL", "UKOIL": "UKOIL", "USOIL.S": "USOIL.S",
         "XAGUSD": "XAGUSD", "COPPER": "Copper", "PLATINUM": "Platinum"}
SLIP_SECONDS = 5


def settings_with_extra(s: Settings) -> Settings:
    m = dict(s.symbol_map)
    for k, v in EXTRA.items():
        m.setdefault(k, v)
    s.symbol_map = m
    return s


def _swap_price(mt5, info, side: int, price: float) -> float:
    """Swap per rollover for 1 lot, as a price distance (negative = cost)."""
    v = info.swap_long if side == 1 else info.swap_short
    mode = info.swap_mode
    if mode == getattr(mt5, "SYMBOL_SWAP_MODE_POINTS", 1):
        return v * info.point
    if mode in (getattr(mt5, "SYMBOL_SWAP_MODE_CURRENCY_SYMBOL", 2), getattr(mt5, "SYMBOL_SWAP_MODE_CURRENCY_MARGIN", 3),
                getattr(mt5, "SYMBOL_SWAP_MODE_CURRENCY_DEPOSIT", 4)):
        if mode == getattr(mt5, "SYMBOL_SWAP_MODE_CURRENCY_DEPOSIT", 4) and info.trade_tick_value:
            return v * info.trade_tick_size / info.trade_tick_value
        return v / info.trade_contract_size            # money per lot / units per lot = price distance
    if mode in (getattr(mt5, "SYMBOL_SWAP_MODE_INTEREST_CURRENT", 5), getattr(mt5, "SYMBOL_SWAP_MODE_INTEREST_OPEN", 6)):
        return price * v / 100 / 360                   # yearly % of the price, per day
    return 0.0


def measure(symbols=None, days: int = 4) -> dict:
    from . import mt5_link
    s = settings_with_extra(Settings.load())
    mt5_link.configure(s)
    mt5 = mt5_link.connect()
    out = {}
    for name in symbols or MAIN + list(EXTRA):
        sym = mt5_link.broker_symbol(name, s)
        mt5.symbol_select(sym, True)
        info = mt5.symbol_info(sym)
        if info is None:
            print("skip", name)
            continue
        end = datetime.now(timezone.utc) + timedelta(hours=4)
        start = end - timedelta(days=days)
        t = mt5.copy_ticks_range(sym, start, end, mt5.COPY_TICKS_INFO)
        r = mt5.copy_rates_range(sym, mt5.TIMEFRAME_M1, start, end)
        row = {"broker": sym, "point": info.point, "swap_3day": int(info.swap_rollover3days),
               "spread_factor": 1.0, "slip": 0.0}
        if t is not None and len(t) and r is not None and len(r):
            t = pd.DataFrame(t)
            t["spr"] = (t.ask - t.bid) / info.point
            t["mid"] = (t.ask + t.bid) / 2
            t["m"] = (t.time // 60) * 60
            first = t.groupby("m").first()
            later = t.assign(dt=t.time - t.m)
            mid_late = later[later.dt <= SLIP_SECONDS].groupby("m").mid.last()
            c = pd.DataFrame(r).set_index("time")
            j = c.join(first[["spr", "mid"]], how="inner").join(mid_late.rename("mid5"), how="inner")
            j = j[j.spread > 0]
            if len(j) > 200:
                row["spread_factor"] = round(float(max(1.0, (j.spr / j.spread).mean())), 3)
                row["slip"] = float((j.mid5 - j.mid).abs().median())
                row["candles_checked"] = int(len(j))
            price = float(c.close.iloc[-1])
        else:
            price = float(getattr(info, "bid", 0) or 0)
        row["swap_long"] = _swap_price(mt5, info, 1, price)
        row["swap_short"] = _swap_price(mt5, info, -1, price)
        out[name] = row
        print(name, row, flush=True)
        time.sleep(1)                       # gentle on the terminal
    os.makedirs(REPORTS_DIR, exist_ok=True)
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump({"measured_utc": datetime.now(timezone.utc).isoformat(timespec="minutes"),
                   "commission": 0.0, "slip_seconds": SLIP_SECONDS, "symbols": out}, f, indent=2)
    return out


def load() -> dict:
    if not os.path.exists(PATH):
        return {}
    with open(PATH, encoding="utf-8") as f:
        return json.load(f).get("symbols", {})


def rollovers(times: pd.Series, swap_3day: int) -> np.ndarray:
    """Per candle: how many days of swap are charged at its start (0, 1, or 3 on the triple day).

    The broker's day ends at 17:00 New York (00:00 server time on HFM). Candle k
    starts a new broker day if its broker date differs from candle k-1's.
    """
    from zoneinfo import ZoneInfo
    ny = times.dt.tz_localize("UTC").dt.tz_convert(ZoneInfo("America/New_York"))
    broker_day = (ny + pd.Timedelta(hours=7)).dt.tz_localize(None).dt.normalize()
    new = broker_day.ne(broker_day.shift()).to_numpy().copy()
    new[0] = False
    # MT5 weekday numbering: 0 = Sunday ... 6 = Saturday; the rollover that ENDS that day is tripled
    prev_day = broker_day.shift().dt.dayofweek.to_numpy()          # pandas: Monday=0
    mt5_wd = (np.nan_to_num(prev_day, nan=-1) + 1) % 7
    mult = np.where(new, np.where(mt5_wd == swap_3day, 3, 1), 0)
    # weekend gap: Friday's rollover is one rollover (the broker charges the weekend on the triple day)
    return mult.astype(float)


if __name__ == "__main__":
    measure()
