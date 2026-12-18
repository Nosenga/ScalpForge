import sys, time, json, csv
sys.path.insert(0, r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge")
import MetaTrader5 as mt5
from scalpforge import research as rs, mt5_link
from scalpforge.config import Settings
NAMES = ["USA100", "USA30", "USA500", "GER40", "HK50", "UK100", "JPN225", "AUS200",
         "US100.F", "US30.F", "US500.F", "GER40.F", "USOIL", "UKOIL", "USOIL.S", "XAGUSD", "Copper", "Platinum"]
base = Settings.load()
smap = dict(base.symbol_map); smap.update({n.upper(): n for n in NAMES})
base.symbol_map = smap
mt5_link.configure(base)
mt5.initialize()
ok = []
for n in NAMES:
    mt5.symbol_select(n, True); time.sleep(1)
    try:
        for tf in ("M1", "M5"):
            df, pt = rs.load(n.upper(), tf, base, refresh=False)
            print(n, tf, len(df), df.time.iloc[0], df.time.iloc[-1], "median spread", df.spread.median(), flush=True)
            time.sleep(2)                               # gentle on the terminal
        ok.append(n.upper())
    except Exception as e:
        print("skip", n, e, flush=True)
rs.Settings.load = classmethod(lambda cls: base)
captured = {}
rs.write_report = lambda rows, secs: captured.setdefault("rows", rows)
sys.argv = ["x", "--symbols", ",".join(ok)]
rs.main()
json.dump(captured["rows"], open(sys.argv[0].replace(".py", ".json") if False else r"C:\Users\godfr\AppData\Local\Temp\claude\s\788924583100\scratchpad\idx_rows.json", "w"), default=str)
print("DONE", len(captured["rows"]))
