"""
Scalping strategies. Each one looks only at CLOSED candles and returns, for
every candle, a signal (+1 buy, -1 sell, 0 nothing) decided at that candle's
close. Entry is at the NEXT candle's open. Stops and targets are distances in
price, set from ATR14 so they scale with volatility:

    stop   = sl_atr x ATR14
    target = rr x stop   (bb_revert: the middle band, at least 0.5 x stop)

The same functions drive the backtest and the live bot, so what was tested is
what runs.
"""

import numpy as np
import pandas as pd

# UTC hours. London 07-16, New York 12-21; london_ny = 07:00-20:59.
SESSIONS = {"all": (0, 24), "london_ny": (7, 21), "london": (7, 16)}


def ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False).mean()


def rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def _session_mask(df: pd.DataFrame, session: str) -> np.ndarray:
    a, b = SESSIONS[session]
    h = df["time"].dt.hour.to_numpy()
    return (h >= a) & (h < b)


# ---------------------------------------------------------------- strategies

def ema_pullback(df):
    """Trend pullback: EMA9 > EMA21 > EMA50, candle dips to EMA21 and closes back above it, bullish."""
    c, o, h, l = df["close"], df["open"], df["high"], df["low"]
    e9, e21, e50 = ema(c, 9), ema(c, 21), ema(c, 50)
    up = (e9 > e21) & (e21 > e50) & (l <= e21) & (c > e21) & (c > o)
    dn = (e9 < e21) & (e21 < e50) & (h >= e21) & (c < e21) & (c < o)
    return up.astype(int) - dn.astype(int), None


def bb_revert(df):
    """Range mean reversion: close outside Bollinger(20, 2) with RSI7 extreme while EMA20/50 are flat."""
    c = df["close"]
    mid = c.rolling(20).mean()
    sd = c.rolling(20).std()
    a = atr(df)
    flat = (ema(c, 20) - ema(c, 50)).abs() < 0.5 * a
    r = rsi(c, 7)
    up = flat & (c < mid - 2 * sd) & (r < 25)
    dn = flat & (c > mid + 2 * sd) & (r > 75)
    target = (mid - c).abs()          # distance back to the middle band
    return up.astype(int) - dn.astype(int), target


def donchian_break(df):
    """Momentum breakout: close beyond the prior 20-candle high/low while ATR is above its 100-candle median."""
    c = df["close"]
    hi = df["high"].rolling(20).max().shift()
    lo = df["low"].rolling(20).min().shift()
    a = atr(df)
    hot = a > a.rolling(100).median()
    e50 = ema(c, 50)
    up = hot & (c > hi) & (c > e50)
    dn = hot & (c < lo) & (c < e50)
    return up.astype(int) - dn.astype(int), None


def rsi2_trend(df):
    """Connors-style dip buying: with the trend (EMA200), RSI2 below 10 buys, above 90 sells."""
    c = df["close"]
    e200 = ema(c, 200)
    r = rsi(c, 2)
    up = (c > e200) & (r < 10)
    dn = (c < e200) & (r > 90)
    return up.astype(int) - dn.astype(int), None


def london_orb(df):
    """Opening-range breakout: range of 06:00-06:59 UTC; first close beyond it between 07:00 and 09:59, once a day."""
    t = df["time"]
    day = t.dt.normalize()
    hr = t.dt.hour
    in_range = hr == 6
    rh = df["high"].where(in_range).groupby(day).transform("max")
    rl = df["low"].where(in_range).groupby(day).transform("min")
    window = (hr >= 7) & (hr < 10)
    c = df["close"]
    raw = np.where(window & (c > rh), 1, np.where(window & (c < rl), -1, 0))
    sig = pd.Series(raw, index=df.index)
    # only the first breakout of each day
    first = sig.ne(0) & ~sig.ne(0).groupby(day).cumsum().gt(1)
    return sig.where(first, 0).astype(int), None


def ma_cross(df):
    """Moving-average crossover: EMA9 crosses above EMA21 buys, below sells, only with the EMA200 trend."""
    c = df["close"]
    f, s, t = ema(c, 9), ema(c, 21), ema(c, 200)
    up = (f > s) & (f.shift() <= s.shift()) & (c > t)
    dn = (f < s) & (f.shift() >= s.shift()) & (c < t)
    return up.astype(int) - dn.astype(int), None


STRATEGIES = {
    "ema_pullback": ema_pullback,
    "bb_revert": bb_revert,
    "donchian_break": donchian_break,
    "rsi2_trend": rsi2_trend,
    "london_orb": london_orb,
    "ma_cross": ma_cross,            # added last so the ML filter's strategy ids don't shift
}


# Live-only strategies: they act INSIDE the forming candle, so the candle backtester can't run them.
# donchian_touch = donchian_break, but it enters the moment the bid breaks the level instead of
# waiting for the M5 candle to close (tested on M1 candles: reports/gold_touch_vs_close.md).
LIVE_ONLY = {"donchian_touch": "donchian_break"}      # name -> the tested strategy whose settings it borrows


def touch_levels(done: pd.DataFrame) -> dict:
    """Breakout levels for the FORMING candle, from closed candles only (oldest first).

    up/dn: the prior 20-candle high/low; armed_up/armed_dn: the volatility (ATR above its
    100-candle median) and EMA50 trend conditions of donchian_break, from the last closed candle.
    """
    a = atr(done)
    hot = bool(a.iloc[-1] > a.rolling(100).median().iloc[-1])
    e50 = float(ema(done["close"], 50).iloc[-1])
    up, dn = float(done["high"].iloc[-20:].max()), float(done["low"].iloc[-20:].min())
    return {"up": up, "dn": dn, "atr": float(a.iloc[-1]), "armed_up": hot and up > e50,
            "armed_dn": hot and dn < e50, "hot": hot}


def touch_signal(levels: dict, bid: float) -> int:
    """+1 when the bid is above an armed upper level, -1 below an armed lower one, else 0."""
    up = levels["armed_up"] and bid > levels["up"]
    dn = levels["armed_dn"] and bid < levels["dn"]
    return 0 if up == dn else (1 if up else -1)


def signals(df: pd.DataFrame, name: str, sl_atr: float, rr: float, session: str = "all") -> pd.DataFrame:
    """Signal table for one strategy: signal, sl (price distance), tp (price distance)."""
    sig, target = STRATEGIES[name](df)
    a = atr(df)
    sl = sl_atr * a
    tp = rr * sl if target is None else np.maximum(target, 0.5 * sl)
    sig = sig.where(_session_mask(df, session), 0)
    warm = np.arange(len(df)) < 210          # indicators need history
    sig = sig.where(~warm, 0).fillna(0).astype(int)
    return pd.DataFrame({"signal": sig, "sl": sl, "tp": tp})
