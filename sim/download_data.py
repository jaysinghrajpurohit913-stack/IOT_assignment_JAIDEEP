"""Download 15-min river levels (USGS) and hourly rain (Open-Meteo) into river_data.csv.
Fetches one month at a time, retries, and saves progress in cache/ so it can be re-run.
Usage: python download_data.py            (tries the gauge pairs below in order)
       python download_data.py UP BRIDGE  (your own two USGS site numbers)"""
import json, math, os, sys, time
from concurrent.futures import ThreadPoolExecutor
import pandas as pd, requests

START, END = "2018-01-01", "2019-12-31"
PAIRS = [("03443000", "03447687"),   # French Broad R: Blantyre -> Fletcher, NC
         ("03183500", "03184000"),   # Greenbrier R: Alderson -> Hilldale, WV
         ("03164000", "03168000")]   # New R: Galax -> Allisonia, VA

def get_json(url, params, tries=5):
    for k in range(1, tries + 1):
        try:
            r = requests.get(url, params=params, timeout=(30, 90))
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            print(f"    attempt {k}/{tries} failed: {type(e).__name__}")
            if k == tries:
                raise SystemExit("Server not reachable. Wait a few minutes (or use another "
                                 "network / mobile hotspot) and run again; progress is saved.")
            time.sleep(5 * k)

def month(site, a, b):
    path = f"cache/{site}_{a}.json"
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f)
        except ValueError:                         # damaged file: fetch it again
            print(f"  {path} is damaged, downloading again")
    js = get_json("https://waterservices.usgs.gov/nwis/iv/",
                  dict(format="json", sites=site, parameterCd="00065", startDT=a, endDT=b))
    series = js["value"]["timeSeries"]
    if not series:
        return None
    vals = max((v for s in series for v in s["values"]), key=lambda v: len(v["value"]))["value"]
    if not vals:
        return None
    info = series[0]["sourceInfo"]
    loc = info["geoLocation"]["geogLocation"]
    out = {"name": info["siteName"], "lat": loc["latitude"], "lon": loc["longitude"],
           "t": [v["dateTime"] for v in vals], "v": [float(v["value"]) for v in vals]}
    with open(path + ".tmp", "w") as f:           # never leave a half-written file
        json.dump(out, f)
    os.replace(path + ".tmp", path)
    return out

def level(site):
    starts = pd.date_range(START, END, freq="MS")
    parts, meta, empty = [], None, 0
    spans = [(m.strftime("%Y-%m-%d"), (m + pd.offsets.MonthEnd(1)).strftime("%Y-%m-%d"))
             for m in starts]
    with ThreadPoolExecutor(6) as pool:            # 6 months at a time
        for i in range(0, len(spans), 6):
            batch = spans[i:i + 6]
            for (a, _), d in zip(batch, pool.map(lambda ab: month(site, *ab), batch)):
                if d is None:
                    empty += 1
                    print(f"  {site} {a[:7]}: no data")
                    continue
                meta = d
                parts.append(pd.Series(d["v"], index=pd.to_datetime(d["t"], utc=True)))
                print(f"  {site} {a[:7]}: {len(d['v'])} readings")
            if empty >= 4 and not parts:
                return None, None
    if not parts:
        return None, None
    s = pd.concat(parts).sort_index()
    s = s[s > -999] * 0.3048                       # feet -> metres
    return s[~s.index.duplicated()], meta

def km_between(p, q):
    r = math.pi / 180
    h = (math.sin((q["lat"] - p["lat"]) * r / 2) ** 2 + math.cos(p["lat"] * r)
         * math.cos(q["lat"] * r) * math.sin((q["lon"] - p["lon"]) * r / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(h))

def main():
    os.makedirs("cache", exist_ok=True)
    pairs = [tuple(sys.argv[1:3])] if len(sys.argv) == 3 else PAIRS
    need = int(2 * 365 * 96 * 0.9)                 # about 2 years of 15-min readings
    for up_id, br_id in pairs:
        print(f"\nTrying upstream {up_id}, bridge {br_id}")
        b, bm = level(br_id)
        if b is None or len(b) < need:
            print("  Bridge gauge has too little data, trying next pair.")
            continue
        u, um = level(up_id)
        if u is None or len(u) < need:
            print("  Upstream gauge has too little data, trying next pair.")
            continue
        km = km_between(bm, um)
        if not 10 <= km <= 50:
            print(f"  Gauges are {km:.1f} km apart (need 10-50), trying next pair.")
            continue
        break
    else:
        raise SystemExit("No usable gauge pair. Send this whole output for help.")

    rain = get_json("https://archive-api.open-meteo.com/v1/archive",
                    dict(latitude=bm["lat"], longitude=bm["lon"], start_date=START,
                         end_date=END, hourly="precipitation", timezone="UTC"))["hourly"]
    r = pd.Series(rain["precipitation"], index=pd.to_datetime(rain["time"], utc=True))
    idx = pd.date_range(b.index.min().ceil("15min"), b.index.max(), freq="15min")
    df = pd.DataFrame({"bridge_m": b.reindex(idx), "upstream_m": u.reindex(idx),
                       "rain_mm_h": r.reindex(idx, method="ffill")}, index=idx)
    df.index.name = "time_utc"
    df.to_csv("river_data.csv")
    text = (f"Bridge:   {br_id} {bm['name']}\nUpstream: {up_id} {um['name']}\n"
            f"Straight-line distance: {km:.1f} km\nRows: {len(df)}, "
            f"missing bridge readings: {int(df.bridge_m.isna().sum())}\n")
    with open("stations.txt", "w") as f:
        f.write(text)
    print("\nSaved river_data.csv\n" + text)

if __name__ == "__main__":
    main()