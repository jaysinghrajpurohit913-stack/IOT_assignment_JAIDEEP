"""Run the alert logic on river_data.csv, with injected field faults.
Usage: python flood_sim.py [river_data.csv]   -> results/ folder"""
import os, sys
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from alert_logic import FloodLogic

SEED, STEP_MIN = 42, 15

def crossings(level, thr):
    """Indices where the clean level reaches thr; events within 12 h are merged."""
    out, last_above = [], -10**9
    for i, v in enumerate(level):
        if v >= thr:
            if i - last_above > 48:
                out.append(i)
            last_above = i
    return out

def inject_faults(clean, danger):
    rng = np.random.default_rng(SEED)
    x, n, log = clean.copy(), len(clean), []
    ev = crossings(clean, danger)
    if ev:                                           # 6 h gap during a flood
        g = ev[min(1, len(ev) - 1)]
        s = max(g - 12, 0)
        x[s:s + 24] = np.nan
        log.append(("gap_6h", s, 24))
    while True:                                      # 12 h stuck sensor
        s = int(rng.integers(100, n - 100))
        if np.isfinite(clean[s:s + 48]).all():
            break
    x[s:s + 48] = x[s]
    log.append(("stuck_12h", s, 48))
    free = [i for i in range(10, n - 10) if np.isfinite(x[i]) and not s <= i < s + 48]
    for i in sorted(rng.choice(free, 25, replace=False)):   # 25 debris spikes
        x[i] += rng.uniform(1.0, 3.0)
        log.append(("spike", int(i), 1))
    return x, log

def fit_upstream(bridge, up, floor):
    """Travel time and bridge = a + b*upstream, from high-flow samples."""
    best = None
    for lag in range(0, 49):
        u, h = up[:len(up) - lag], bridge[lag:]
        m = np.isfinite(u) & np.isfinite(h) & (h >= floor)
        if m.sum() < 50:
            continue
        r = np.corrcoef(u[m], h[m])[0, 1]
        if best is None or r > best[0]:
            b, a = np.polyfit(u[m], h[m], 1)
            best = (r, lag, a, b)
    if best is None:
        raise SystemExit("Not enough high-flow data to relate the two gauges.")
    return best

def run(x, up, rain3, th, a, b, margin):
    logic = FloodLogic(*th, a=a, b=b, margin=margin)
    lv = np.zeros(len(x), int)
    flags = {k: np.zeros(len(x), bool) for k in ("spike", "stuck", "silent")}
    for i in range(len(x)):
        lv[i], f = logic.step(float(x[i]), float(up[i]), float(rain3[i]))
        for k in flags:
            flags[k][i] = f[k]
    return lv, flags

def evaluate(clean, lv, th, lo, hi):
    """Lead times and false alarms inside samples [lo, hi)."""
    leads = []
    for c in crossings(clean, th[2]):
        if not lo <= c < hi:
            continue
        if lv[c] >= 3:
            s = c
            while s > 0 and lv[s - 1] >= 3:
                s -= 1
            lead = (c - s) * STEP_MIN
        else:
            later = np.where(lv[c:c + 48] >= 3)[0]
            lead = -int(later[0]) * STEP_MIN if len(later) else None   # None = missed
        leads.append((c, lead))
    false = {}
    for k, thr in enumerate(th, 1):
        on = lv >= k
        starts = np.where(on & ~np.r_[False, on[:-1]])[0]
        count = 0
        for s in starts:
            if not lo <= s < hi:
                continue
            e = s
            while e < len(on) and on[e]:
                e += 1
            seg = clean[s:e + 24]
            if not (seg[np.isfinite(seg)] >= thr).any():
                count += 1
        false[k] = count
    return leads, false

def main():
    df = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else "river_data.csv",
                     index_col=0, parse_dates=True)
    clean, up = df.bridge_m.to_numpy(float), df.upstream_m.to_numpy(float)
    rain3 = df.rain_mm_h.fillna(0).rolling(12, min_periods=1).sum().to_numpy() / 4
    good = clean[np.isfinite(clean)]
    watch, warn, danger = np.quantile(good, [0.96, 0.98, 0.995])
    th, hfl = (watch, warn, danger), good.max()
    n, half = len(clean), len(clean) // 2
    years, half_years = n / (96 * 365.25), half / (96 * 365.25)

    r, lag, a, b = fit_upstream(clean[:half], up[:half], watch)   # first half only
    x, log = inject_faults(clean, danger)

    # choose the Level 3 margin on the FIRST half only
    scores = []
    for margin in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5):
        lv, _ = run(x, up, rain3, th, a, b, margin)
        leads, false = evaluate(clean, lv, th, 0, half)
        late = sum(1 for _, l in leads if l is None or l < 60)
        too_many = false[3] / half_years > 2
        scores.append((too_many, late, false[3], margin))
    margin = min(scores)[3]
    lv, flags = run(x, up, rain3, th, a, b, margin)

    os.makedirs("results", exist_ok=True)
    out = [f"Record: {df.index[0]} to {df.index[-1]} ({years:.2f} years)",
           f"Watch {watch:.2f} m | Warning {warn:.2f} m | Danger {danger:.2f} m | "
           f"Highest {hfl:.2f} m | Deck bottom {hfl + 1.5:.2f} m",
           f"Travel time {lag * STEP_MIN} min, bridge = {a:.3f} + {b:.3f} x upstream (r={r:.3f})",
           f"Level 3 margin chosen on first half: {margin} m",
           f"Sensor height needed to cover Watch level: {hfl + 1.5 - watch:.2f} m (A01NYUB limit 7.5 m)"]
    leads, _ = evaluate(clean, lv, th, 0, n)
    out.append(f"Danger-level crossings: {len(leads)} (case needs at least 4 clear peaks)")
    rows = [{"crossing_utc": df.index[c], "lead_min": "MISSED" if l is None else l,
             "meets_60min": l is not None and l >= 60,
             "half": "tuning" if c < half else "test"} for c, l in leads]
    pd.DataFrame(rows).to_csv("results/lead_times.csv", index=False)
    out += ["", "Lead time table:", pd.DataFrame(rows).to_string(index=False), "", "False alarms:"]
    fr = []
    for name, lo, hi in (("whole", 0, n), ("tuning half", 0, half), ("test half", half, n)):
        _, false = evaluate(clean, lv, th, lo, hi)
        y = (hi - lo) / (96 * 365.25)
        for k in (1, 2, 3):
            fr.append({"period": name, "level": k, "false": false[k], "per_year": round(false[k] / y, 2)})
    pd.DataFrame(fr).to_csv("results/false_alarms.csv", index=False)
    out.append(pd.DataFrame(fr).to_string(index=False))
    out += ["", "Fault handling:"]
    for kind, s, ln in log:
        key = {"gap_6h": "silent", "stuck_12h": "stuck", "spike": "spike"}[kind]
        if kind != "spike":
            hit = np.where(flags[key][s:s + ln])[0]
            out.append(f"{kind} at {df.index[s]}: " +
                       (f"detected after {hit[0] * STEP_MIN} min" if len(hit) else "NOT detected"))
    sp = [s for k, s, _ in log if k == "spike"]
    out.append(f"Spikes rejected: {sum(flags['spike'][i] for i in sp)} of {len(sp)}")
    text = "\n".join(out)
    open("results/summary.txt", "w").write(text)
    print(text)

    fig, (p1, p2) = plt.subplots(2, 1, figsize=(18, 9), sharex=True, height_ratios=[3, 1])
    p1.plot(df.index, x, lw=0.5, color="#999999", label="sensor reading (with faults)")
    p1.plot(df.index, clean, lw=0.9, color="#1f4e99", label="true river level")
    for v, c, name in ((watch, "#6aa84f", "watch"), (warn, "#e69138", "warning"), (danger, "#cc0000", "danger")):
        p1.axhline(v, color=c, ls="--", lw=1, label=name)
    for k, c, mk in ((1, "#6aa84f", "o"), (2, "#e69138", "s"), (3, "#cc0000", "^")):
        s = np.where((lv == k) & (np.r_[0, lv[:-1]] < k))[0]
        p1.scatter(df.index[s], np.nan_to_num(x[s], nan=danger), color=c, marker=mk, zorder=5, label=f"L{k} raised")
    p1.set_ylabel("gauge height (m)")
    p1.legend(ncol=4, fontsize=8)
    p2.step(df.index, lv, color="black", lw=0.7)
    p2.set_ylabel("alert level")
    p2.set_yticks([0, 1, 2, 3])
    fig.tight_layout()
    fig.savefig("results/alerts.png", dpi=150)

if __name__ == "__main__":
    main()
