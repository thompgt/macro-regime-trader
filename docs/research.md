# Research record

Every idea tested against the default rules is listed here with its pass rule,
written before the result was seen. A failed idea stays listed. Individual runs
are in `research/trials.jsonl` (`mrt trials`).

**Data.** Settings may be chosen on SPY, QQQ, IWM, EFA and EEM. EWJ, EWC, EWZ,
EWH and MDY are the locked holdout: they are used once, for a candidate that
has already passed, and never to choose between candidates.

**Grid.** Ten ticker-eras: the five tickers above over 2005-2014 and from 2015
on. Run it with `python scripts/evaluate_candidates.py`.

## 1. Volatility forecast for position sizing

- **Now:** the position is cut when 20-day volatility is above target. That
  measure looks backwards and reacts late.
- **Candidate:** a HAR regression. It predicts the variance of the five days a
  new position would first be held, from the last day's, week's and month's
  variance. Daily variance is the squared overnight move plus the Parkinson
  high-low estimate. It is refitted every 21 bars on all earlier bars, leaving
  out those whose outcome was not yet known. No setting is tuned.
- **Passes as a forecast if** its QLIKE error is lower than that of the 20-day
  measure on at least 4 of the 5 tickers, 2005 on.
- **Becomes the default if** it also gives a higher Sharpe than the default
  rules in at least 7 of the 10 ticker-eras, and then on at least 4 of the 5
  holdout tickers.

**Result, 2026-12-25: passes as a forecast, not as the default.**

| QLIKE error | SPY | QQQ | IWM | EFA | EEM |
|---|---|---|---|---|---|
| 20-day | 0.641 | 0.531 | 0.449 | 0.528 | 0.483 |
| HAR | 0.445 | 0.377 | 0.336 | 0.421 | 0.369 |

Its Sharpe was higher in 4 of 10 ticker-eras, against the 7 needed. The holdout was
not opened. The position is only cut above the target and only traded when it has
drifted by a quarter, so most of the better forecast never reaches the portfolio.
That explanation is a guess and has not been tested.

## 2. Yield curve as a macro input

- **Now:** no macro data is used, despite the name.
- **Candidate:** remove the gearing (at most 1.0x) while the yield curve has
  been inverted within the past year. Inverted means that the 63-day average of
  the 10-year yield minus the 3-month yield is below zero. These yields are not
  revised, and a bar only sees curves from earlier days.
- **Becomes the default if** it gives a higher Sharpe in at least 7 of the 10
  ticker-eras, and then on at least 4 of the 5 holdout tickers.
- **Known weakness:** there have been about three inversions since 2005, all
  shared by every ticker. Ten ticker-eras are far fewer than ten independent
  tests, so even a pass would be weak evidence.

**Result, 2026-12-25: does not pass.** Its Sharpe was higher in 6 of 10 ticker-eras,
against the 7 needed. The holdout was not opened.

| Sharpe | SPY | QQQ | IWM | EFA | EEM |
|---|---|---|---|---|---|
| 2005-2014, default | 0.472 | 0.749 | 0.250 | 0.410 | 0.358 |
| 2005-2014, HAR | 0.469 | 0.679 | 0.263 | 0.366 | 0.374 |
| 2005-2014, yield curve | 0.483 | 0.771 | 0.287 | 0.416 | 0.303 |
| 2015 on, default | 0.603 | 0.735 | 0.315 | 0.309 | 0.074 |
| 2015 on, HAR | 0.584 | 0.761 | 0.279 | 0.337 | 0.067 |
| 2015 on, yield curve | 0.612 | 0.629 | 0.283 | 0.428 | 0.068 |
