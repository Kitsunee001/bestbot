"""Yahoo's own answers for 01_data_accuracy.py, straight from its chart API: python 00_download.py <folder>"""
import json, sys, time, urllib.parse, urllib.request
from datetime import datetime,timezone,timedelta
OUT = sys.argv[1]
now=int(datetime(2026,12,24,3,tzinfo=timezone.utc).timestamp())
def get(sym,iv,a,b):
    u=f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval={iv}&period1={a}&period2={b}&includePrePost=false"
    for w in (0,5,15,40,80):
        time.sleep(w)
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"}),timeout=30))["chart"]["result"][0]
        except Exception as e: print(sym,iv,e,flush=True)
D=86400
for sym in ("QQQ","^NDX","NQ=F"):
    parts=[]
    for i in range(4,0,-1):
        a=now-i*7*D; parts.append(get(sym,"1m",a,a+7*D)); time.sleep(2)
    json.dump(parts,open(f"{OUT}/{sym}_1m.json","w"))
    json.dump(get(sym,"5m",now-58*D,now),open(f"{OUT}/{sym}_5m.json","w")); time.sleep(2)
    json.dump(get(sym,"1d",now-120*D,now),open(f"{OUT}/{sym}_1d.json","w")); time.sleep(2)
    print(sym,[len(p["timestamp"]) if p else None for p in parts],flush=True)
now = int(time.time())
for sym in ("QQQ", "^NDX", "NQ=F"):              # E2: hourly bars, about two years
    json.dump(get(sym, "1h", now - 725 * D, now), open(f"{OUT}/{sym}_1h.json", "w")); time.sleep(2)
    json.dump(get(sym, "1d", now - 760 * D, now), open(f"{OUT}/{sym}_1d2.json", "w")); time.sleep(2)
