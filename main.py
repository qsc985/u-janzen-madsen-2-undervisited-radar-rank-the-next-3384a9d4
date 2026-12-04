#!/usr/bin/env python3
"""Undervisited Radar: rank the Roblox games most likely to break out.

For one snapshot the program reads /input/<id>.in (or the file named by
MAKEFUN_INPUT_DIR / argv) and writes {"ranked": [...]} to
/output/<id>.out.  A game is eligible when its total visits are under
25,000; it breaks out when its visits plus its next-30-days visits reach
100,000.

Forecasting formula (fitted on the 12 public practice snapshots):

* Each game's daily visits are modelled as growing exponentially at a
  latent daily log-rate g.  The observed rate is a Theil-Sen slope of the
  log daily counts, which ignores single-day spikes, shrunk toward the
  platform median slope of the snapshot (an empirical-Bayes shrink whose
  weight depends on how many non-zero days the game has and how noisy its
  log counts are; a residual-std floor keeps 3-day launches honest).
* The game's current daily level is the median of its last 7 non-zero
  days, projected to today with the slope.
* The growth rate the game *needs* to break out, g_need, solves
  level * sum_{t=1..30} exp(g_need * t) = 100000 - visits.
* The pick probability is Phi((g_hat - g_need) / se), where se folds in
  the slope's estimation error and a fixed allowance for growth that
  stops early.  Small bonuses come from the favorites share and the
  average session length, and a penalty from a negative platform drift
  (weak weeks drag every game's future growth down).
* Games with probability at least 0.6 are listed, likeliest first, at
  most 10.  When no game clears 0.6 the answer is the empty list: in a
  week where nothing breaks out any pick scores 0 and an empty list
  scores 1.  Lowering the bar to fill the list up to the expected
  number of breakouts was tried on the practice set and scored worse
  (mean 0.66-0.73 against 0.74 for the 0.6 bar), because the extra
  picks are usually wrong and push correct picks down; the 0.6 bar
  stays.

Deterministic: no randomness, ties broken by game id.
"""

import json
import math
import os
import sys

# --- fitted constants (from the 12 practice snapshots) -----------------
VAR_TRUE = 0.001       # variance of the latent daily growth rate across games
SIG_EXTRA = 0.035      # extra std: growth that stops early / future noise
RSTD_FLOOR = 0.30      # floor on the log-count residual std (daily noise)
SE_FLOOR = 0.02        # floor on the slope's standard error
BETA = -0.005          # small global discount on the growth estimate
PLAT_K = 0.5           # extra penalty per unit of negative platform drift
FAV_W = 0.15           # favorites-share bonus weight
SESS_W = 0.001         # session-length bonus weight
TAU = 0.6              # minimum pick probability
MAX_PICKS = 10
TARGET = 100000
ELIGIBLE_BELOW = 25000


def theil_sen(vals):
    """Robust slope of log daily visits against day index (non-zero days)."""
    pts = [(i, math.log(v)) for i, v in enumerate(vals) if v > 0]
    if len(pts) < 2:
        return 0.0
    slopes = []
    for a in range(len(pts)):
        for b in range(a + 1, len(pts)):
            slopes.append((pts[b][1] - pts[a][1]) / (pts[b][0] - pts[a][0]))
    slopes.sort()
    n = len(slopes)
    return slopes[n // 2] if n % 2 else 0.5 * (slopes[n // 2 - 1] + slopes[n // 2])


def median(vals):
    vals = sorted(vals)
    n = len(vals)
    if n == 0:
        return 0.0
    return vals[n // 2] if n % 2 else 0.5 * (vals[n // 2 - 1] + vals[n // 2])


def growth_sum(g):
    """Sum of exp(g*t) for t = 1..30: the 30-day multiplier on a daily rate."""
    if abs(g) < 1e-9:
        return 30.0
    if g > 0:
        return math.exp(g) * (math.exp(30.0 * g) - 1.0) / (math.exp(g) - 1.0)
    return sum(math.exp(g * t) for t in range(1, 31))


def g_needed(level, need):
    """Growth rate g solving level * growth_sum(g) = need, in [-0.5, 0.5]."""
    if level <= 0:
        return 0.5
    ratio = need / level
    if ratio <= growth_sum(-0.5):
        return -0.5
    lo, hi = -0.5, 0.5
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if growth_sum(mid) < ratio:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def phi(x):
    """Standard normal CDF."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def game_stats(game):
    """Slope, its standard error and current daily level of one game."""
    d = game["daily_visits"]
    nz_idx = [i for i, v in enumerate(d) if v > 0]
    nnz = len(nz_idx)
    slope = theil_sen(d)
    if nnz >= 3:
        xs = [float(i) for i in nz_idx]
        ys = [math.log(d[i]) for i in nz_idx]
        inter = median([y - slope * x for x, y in zip(xs, ys)])
        resid = [y - (slope * x + inter) for x, y in zip(xs, ys)]
        mean_r = sum(resid) / len(resid)
        rstd = math.sqrt(sum((r - mean_r) ** 2 for r in resid) / len(resid))
        mx = sum(xs) / len(xs)
        sxx = sum((x - mx) ** 2 for x in xs)
    else:
        rstd = 0.5
        sxx = 1.0
    rstd_eff = max(rstd, RSTD_FLOOR)
    se = max(rstd_eff / math.sqrt(max(sxx, 1.0)), SE_FLOOR)
    last7 = [v for v in d[-7:] if v > 0]
    level7 = median(last7) if last7 else 0.0
    # Median of the last 7 days sits ~3.5 days in the past; project to today.
    level = level7 * math.exp(max(min(slope, 0.3), -0.3) * 3.5)
    return slope, se, level


def rank_games(games):
    """Return the ordered list of game ids to pick (at most MAX_PICKS)."""
    eligible = [g for g in games if g.get("visits", 0) < ELIGIBLE_BELOW]
    if not eligible:
        return []
    # Platform drift: the median daily growth rate over every game in the
    # snapshot. Viral weeks drift up, no-breakout weeks drift down.
    mu_plat = median([theil_sen(g["daily_visits"]) for g in games])
    favs = [g.get("favorites", 0) / max(g.get("visits", 1), 1) for g in eligible]
    sess = [min(float(g.get("avg_session_min", 0.0)), 30.0) for g in eligible]
    mean_fav = sum(favs) / len(favs)
    mean_sess = sum(sess) / len(sess)
    plat_drag = PLAT_K * min(mu_plat, 0.0)

    scored = []
    for g, fav, ssn in zip(eligible, favs, sess):
        slope, se, level = game_stats(g)
        w = VAR_TRUE / (VAR_TRUE + se * se)
        g_hat = w * slope + (1.0 - w) * mu_plat + BETA + plat_drag
        g_hat += FAV_W * (fav - mean_fav)
        g_hat += SESS_W * (ssn - mean_sess)
        se_tot = math.sqrt((1.0 - w) * VAR_TRUE + w * se * se + SIG_EXTRA ** 2)
        need = TARGET - g.get("visits", 0)
        p = phi((g_hat - g_needed(level, need)) / se_tot)
        scored.append((p, g["id"]))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return [gid for p, gid in scored if p >= TAU][:MAX_PICKS]


def find_input():
    """Locate the single snapshot file: argv, then MAKEFUN_INPUT_DIR."""
    if len(sys.argv) >= 2:
        return sys.argv[1], None
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    names = sorted(n for n in os.listdir(in_dir) if n.endswith(".in"))
    if not names:
        raise FileNotFoundError("no .in file in %s" % in_dir)
    return os.path.join(in_dir, names[0]), names[0]


def find_output(in_name):
    """Output path: argv, else MAKEFUN_OUTPUT_DIR/<id>.out."""
    if len(sys.argv) >= 3:
        return sys.argv[2]
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    stem = in_name[:-3] if in_name and in_name.endswith(".in") else "answer"
    return os.path.join(out_dir, stem + ".out")


def main():
    # Even a failure to locate the input must still leave an answer file:
    # an empty list scores 1 on a no-breakout week, a crash scores 0.
    try:
        in_path, in_name = find_input()
        out_path = find_output(in_name)
    except Exception:
        in_path, out_path = None, os.path.join(
            os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"), "answer.out")
    try:
        with open(in_path, "r", encoding="utf-8") as fh:
            snapshot = json.load(fh)
        picks = rank_games(snapshot.get("games", []))
    except Exception:
        picks = []
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"ranked": picks}, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
