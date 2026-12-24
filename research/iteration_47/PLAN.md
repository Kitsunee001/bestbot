# Iteration 47, execution and data: plan

Written on 24 December 2026, before the results of E1 and E2 were seen. (E0, the check of iteration 42's data claim, ran first.)

**E1. Does a faster entry earn more? (real ticks)** Same 813 signals, costs and exits as `research/engineering/02_tick_delays.py`. New: a
paired test of 5, 10, 20, 30 and 60 s against today's 381 s, trade by trade. Main number: 20 s minus 381 s in 2023-26,
net bp per trade, 95% interval from 10,000 resamples of whole months. "Faster earns more" is claimed only if that interval is above
zero. The other delays and 2019-26 are shown as context.

**E2. Which price should make the signal?** The backtests use the index CFD (HistData). The live bot uses QQQ. Yahoo's hourly
bars (about two years) give the opening price and the prices at 10:30, 11:30, 12:30, 13:30, 14:30 and 15:30 New York, for QQQ, the
index (^NDX) and its future (NQ=F). For each source: the live band (14 sessions, previous close) and gap filter, per check: outside the band, on
which side, and does the filter let it through.
- Main number: share of checks with the same answer as HistData, for ^NDX against QQQ (exact McNemar test).
- Second: what the first allowed signal of each day earned on the index until 15:30, at 1 bp a side, for each source. Shown with its
  interval. It isn't used to choose, because two years of one trade a day can't separate sources that agree on most days.
- The live source changes to ^NDX only if it agrees with HistData more often (p < 0.05), its minutes are complete at the check
  as fast as QQQ's, and the second number isn't clearly worse (interval of the difference not wholly below zero).
