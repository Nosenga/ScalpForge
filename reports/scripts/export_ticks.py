"""Export XAUUSD ticks from MT5 for the Blues Chaser tick test.

Run from the ScalpForge folder, with MT5 open (or MT5_LOGIN etc. in .env):
    .venv\\Scripts\\python.exe reports\\scripts\\export_ticks.py            (last 60 days)
    .venv\\Scripts\\python.exe reports\\scripts\\export_ticks.py 120        (last 120 days)

Writes state/cache/XAUUSD_ticks.pkl (time UTC, bid, ask) and prints how many days the broker actually returned.
Read-only: it places no orders."""
import os, sys
from datetime import datetime, timedelta, timezone
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from scalpforge import mt5_link
from scalpforge.config import Settings, STATE_DIR

days = int(sys.argv[1]) if len(sys.argv) > 1 else 60
s = Settings.load(); mt5_link.configure(s)
mt5 = mt5_link.connect()
sym = mt5_link.broker_symbol("XAUUSD", s)
mt5.symbol_select(sym, True)
off = mt5_link.server_offset_hours(s)
end = datetime.now(timezone.utc) + timedelta(hours=off + 1)
parts, day = [], end - timedelta(days=days)
while day < end:                       # one day at a time: the terminal limits one request's size
    nxt = day + timedelta(days=1)
    t = mt5.copy_ticks_range(sym, day, nxt, mt5.COPY_TICKS_INFO)
    if t is not None and len(t):
        parts.append(pd.DataFrame(t)[["time_msc", "bid", "ask"]])
    day = nxt
if not parts:
    sys.exit(f"MT5 returned no ticks: {mt5.last_error()}")
df = pd.concat(parts).drop_duplicates("time_msc").sort_values("time_msc")
df["time"] = pd.to_datetime(df.time_msc, unit="ms") - pd.Timedelta(hours=off)
df = df[["time", "bid", "ask"]].reset_index(drop=True)
os.makedirs(os.path.join(STATE_DIR, "cache"), exist_ok=True)
out = os.path.join(STATE_DIR, "cache", "XAUUSD_ticks.pkl")
df.to_pickle(out)
print(f"{len(df):,} ticks, {df.time.iloc[0]} to {df.time.iloc[-1]} UTC "
      f"({(df.time.iloc[-1] - df.time.iloc[0]).days} days) -> {out}")
