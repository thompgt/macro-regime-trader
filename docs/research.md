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
