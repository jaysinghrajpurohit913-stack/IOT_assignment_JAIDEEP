// Same logic as sim/alert_logic.py. One step() = one 15-minute reading.
#pragma once
#include <math.h>

struct FloodLogic {
  float watch, warn, danger, a, b, margin;
  float good = NAN, pending = NAN, lastRaw = NAN, flatUp = NAN, up = NAN;
  int flat = 0, missing = 0, below = 0, level = 0, peakBelow = 0, upAge = 0;
  float hist[5], upHist[5];
  int nH = 0, nU = 0;
  bool spike = false, stuck = false, silent = false;

  static void push(float *h, int &n, float v) {
    if (n == 5) { for (int i = 0; i < 4; i++) h[i] = h[i + 1]; n = 4; }
    h[n++] = v;
  }

  int step(float raw, float upIn, float rain3 = 0) {
    spike = false;
    if (isnan(raw)) { missing++; flat = 0; }
    else {
      missing = 0;
      if (!isnan(lastRaw) && fabsf(raw - lastRaw) < 1e-4f) flat++;
      else { flat = 0; flatUp = upIn; }
      lastRaw = raw;
      if (!isnan(good) && fabsf(raw - good) > 0.5f) {
        if (!isnan(pending) && fabsf(raw - pending) <= 0.4f) { good = raw; pending = NAN; }
        else { pending = raw; spike = true; }
      } else { good = raw; pending = NAN; }
    }
    stuck = flat >= 24 || (flat >= 8 && !isnan(upIn) && !isnan(flatUp) && fabsf(upIn - flatUp) >= 0.15f);
    silent = missing >= 2;
    bool bad = stuck || silent || isnan(good);

    if (!isnan(good)) push(hist, nH, good);
    float rate = (nH == 5 && !bad) ? hist[4] - hist[0] : 0;

    if (!isnan(upIn)) { up = upIn; upAge = 0; } else upAge++;
    bool haveUp = !isnan(up) && upAge <= 4;
    if (haveUp) push(upHist, nU, up);
    bool rising = haveUp && upHist[nU - 1] - upHist[0] > 0.05f;
    float fc = haveUp ? a + b * up : NAN;

    float L = good, trend = L + (rate > 0 ? rate : 0) * 1.25f, d3 = danger - margin;
    int want = 0;
    if (!bad && (L >= watch || (rate >= 0.15f && L >= watch - 0.5f) ||
                 (rain3 >= 20 && rate > 0 && L >= watch - 0.3f))) want = 1;
    if (haveUp && rising && fc >= watch && want < 1) want = 1;
    if ((!bad && (L >= warn || (L >= watch && trend >= warn))) ||
        (haveUp && fc >= warn && (rising || bad))) want = 2;
    if ((!bad && (L >= d3 || (L >= warn && trend >= danger))) ||
        (haveUp && fc >= d3 && (rising || bad))) want = 3;

    if (want >= level) { level = want; below = 0; peakBelow = 0; }
    else if (bad) { below = 0; peakBelow = 0; }
    else {
      below++;
      if (want > peakBelow) peakBelow = want;
      if (below >= 8) { level = peakBelow; below = 0; peakBelow = 0; }
    }
    return level;
  }
};
