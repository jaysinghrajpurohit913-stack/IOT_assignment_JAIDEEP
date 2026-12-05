"""3-level flood alert logic. One call of step() = one 15-minute reading.
wokwi/alert_logic.h is the same logic in C++."""
import math

SPIKE_JUMP, SPIKE_CONFIRM = 0.5, 0.4     # m
STUCK_LONG, STUCK_SHORT, STUCK_UP = 24, 8, 0.15   # samples, samples, m
SILENT_N, CLEAR_N = 2, 8                 # samples (8 = 2 hours)

nan = float("nan")
ok = lambda x: not math.isnan(x)

class FloodLogic:
    def __init__(self, watch, warn, danger, a=0.0, b=1.0, margin=0.1):
        self.watch, self.warn, self.danger = watch, warn, danger
        self.a, self.b, self.margin = a, b, margin
        self.good = self.pending = self.last_raw = self.flat_up = nan
        self.flat = self.missing = self.below = self.level = self.peak_below = 0
        self.hist, self.up_hist, self.up_age = [], [], 0
        self.up = nan

    def step(self, raw, up, rain3h=0.0):
        # 1. silent / spike / stuck checks on the bridge sensor
        spike = False
        if not ok(raw):
            self.missing += 1
            self.flat = 0
        else:
            self.missing = 0
            if ok(self.last_raw) and abs(raw - self.last_raw) < 1e-4:
                self.flat += 1
            else:
                self.flat, self.flat_up = 0, up
            self.last_raw = raw
            if ok(self.good) and abs(raw - self.good) > SPIKE_JUMP:
                if ok(self.pending) and abs(raw - self.pending) <= SPIKE_CONFIRM:
                    self.good, self.pending = raw, nan      # confirmed: real change
                else:
                    self.pending, spike = raw, True         # hold, wait for next
            else:
                self.good, self.pending = raw, nan
        stuck = self.flat >= STUCK_LONG or (
            self.flat >= STUCK_SHORT and ok(up) and ok(self.flat_up)
            and abs(up - self.flat_up) >= STUCK_UP)
        silent = self.missing >= SILENT_N
        bad = stuck or silent or not ok(self.good)

        # 2. rate of rise over the last hour (m/h)
        if ok(self.good):
            self.hist = (self.hist + [self.good])[-5:]
        rate = self.hist[-1] - self.hist[0] if len(self.hist) == 5 and not bad else 0.0

        # 3. upstream gauge: hold last value for up to 1 hour
        if ok(up):
            self.up, self.up_age = up, 0
        else:
            self.up_age += 1
        have_up = ok(self.up) and self.up_age <= 4
        if have_up:
            self.up_hist = (self.up_hist + [self.up])[-5:]
        rising = have_up and self.up_hist[-1] - self.up_hist[0] > 0.05
        fc = self.a + self.b * self.up if have_up else nan   # forecast bridge level

        # 4. level wanted by this reading
        L = self.good
        trend = L + max(rate, 0) * 1.25
        d3 = self.danger - self.margin
        want = 0
        if not bad and (L >= self.watch or (rate >= 0.15 and L >= self.watch - 0.5)
                        or (rain3h >= 20 and rate > 0 and L >= self.watch - 0.3)):
            want = 1
        if have_up and rising and fc >= self.watch:
            want = max(want, 1)
        if (not bad and (L >= self.warn or (L >= self.watch and trend >= self.warn))) \
                or (have_up and fc >= self.warn and (rising or bad)):
            want = 2
        if (not bad and (L >= d3 or (L >= self.warn and trend >= self.danger))) \
                or (have_up and fc >= d3 and (rising or bad)):
            want = 3

        # 5. raise at once; clear only after 2 h continuously below, with a good sensor
        if want >= self.level:
            self.level, self.below, self.peak_below = want, 0, 0
        elif bad:
            self.below, self.peak_below = 0, 0
        else:
            self.below += 1
            self.peak_below = max(self.peak_below, want)
            if self.below >= CLEAR_N:
                self.level, self.below, self.peak_below = self.peak_below, 0, 0
        return self.level, {"spike": spike, "stuck": stuck, "silent": silent}
