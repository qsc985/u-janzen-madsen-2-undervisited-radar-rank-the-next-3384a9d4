[![Undervisited Radar on make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![Play the forecaster](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/play.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/qsc985/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/qsc985/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

# Undervisited Radar

A forecaster that reads one snapshot of Roblox games (each under 25,000
visits) and ranks the ones most likely to pass 100,000 visits within the
next 30 days.

`main.py` (Python 3.13, standard library only) reads the snapshot from
`/input/<id>.in` and writes `{"ranked": [...]}` — at most 10 eligible
game ids, likeliest first — to `/output/<id>.out`. When no game clears
the bar it writes an empty list, which is the correct answer for a week
where nothing breaks out.

## How it forecasts

Each game's daily visits are treated as exponential growth at a latent
daily log-rate. The observed rate is a Theil–Sen slope of the log daily
counts (robust to single-day spikes), shrunk toward the snapshot's
platform median slope — viral weeks drift up, no-breakout weeks drift
down — with the shrink weight set by how many non-zero days the game
has and how noisy its counts are. The game's current daily level is the
median of its last 7 non-zero days, projected to today with the slope.
From that level the program works out the growth rate the game *needs*
to reach 100,000 visits in 30 days, and turns the gap between its
estimated rate and the needed rate into a breakout probability
(normal CDF over the estimation error plus an allowance for growth
that stops early). Small bonuses come from the favorites share and the
average session length, and a penalty from a negative platform drift.
Games with probability ≥ 0.6 are picked, likeliest first.

## Local check

On the 13 public examples the entry passes every case (score ≥ 0.4
bar, 1.0 on the example and on all three no-breakout weeks):

| case | score | case | score |
| ---- | ----- | ---- | ----- |
| ex1  | 1.0000 | p07 | 0.6390 |
| p01  | 0.6131 | p08 | 0.8007 |
| p02  | 0.6131 | p09 | 0.7760 |
| p03  | 0.7654 | p10 | 1.0000 |
| p04  | 0.7227 | p11 | 1.0000 |
| p05  | 0.5531 | p12 | 1.0000 |
| p06  | 0.4483 |     |        |

Each case runs in ~0.1 s, well inside the 2 s cap, and the output is
deterministic (verified byte-identical across repeated runs).
