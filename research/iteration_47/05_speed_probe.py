"""Temporary (iteration 47): fetching and clock times on this machine. Prints one JSON line."""
import json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
out = {}
def t(name, fn):
    a = time.perf_counter()
    try: fn(); ok = True
    except Exception as e: ok = f"{type(e).__name__}: {e}"[:100]
    out.setdefault(name, []).append([round(time.perf_counter() - a, 3), ok])
t("python start + imports", lambda: subprocess.run([sys.executable, "-c", "import bestbot_core.live, bot.alerts, yfinance"], check=True))
t("same, ready-made environment", lambda: subprocess.run(["/tmp/env/bin/python", "-c", "import bestbot_core.live, bot.alerts, yfinance"], check=True))
import pandas as pd, requests
from bot import p0 as P
from bestbot_core import on_time as OT
day = pd.Timestamp("2026-12-23")
def reads(f): return [lambda: f.today("QQQ", day), lambda: f.band_history("QQQ", day), lambda: f.prev_close("QQQ", day), lambda: f.prev_close("^NDX", day)]
def seq():
    f = P.YahooMinuteFeed(); [r() for r in reads(f)]
def par():
    f = P.YahooMinuteFeed(); f.yf
    with ThreadPoolExecutor(4) as ex: [x.result() for x in [ex.submit(r) for r in reads(f)]]
def bar_only():
    f = P.YahooMinuteFeed(); c = f.today("QQQ", day)[3]; assert (c == c).sum() == 390, (c == c).sum()
    out.setdefault("requests", []).append(f.requests)
s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0"
def direct():
    r = s.get("https://query1.finance.yahoo.com/v8/finance/chart/QQQ", params={"interval": "1m", "range": "1d"}, timeout=10); r.raise_for_status(); r.json()["chart"]["result"][0]["timestamp"]
seq()                                                     # the first call also sets up Yahoo's cookie
for _ in range(6):
    out.setdefault("no cookie", 0)
    for n, fn in (("4 reads one after another", seq), ("4 reads at once", par), ("only the day's minutes", bar_only), ("only the day's minutes, plain request", direct)):
        t(n, fn); time.sleep(1.5)
sk = []
for _ in range(20):
    a = time.perf_counter(); v = OT.clock_skew_s(); sk.append([v, round(time.perf_counter() - a, 3)]); time.sleep(3)
out["clock"] = sk
print("PROBE " + json.dumps(out))
