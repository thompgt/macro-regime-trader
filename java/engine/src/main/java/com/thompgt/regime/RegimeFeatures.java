package com.thompgt.regime;

/** The columns a regime is decided from. Kept inside the package, so they are not copied. */
record RegimeFeatures(
        double[] fastMean,
        double[] slowMean,
        double[] trendMean,
        double[] reclaimMean,
        double[] volatility,
        double[] volatilityRank,
        double[] volumeZScore) {

    // A rank among fewer values than this says little.
    private static final int MIN_RANKED = 60;

    static RegimeFeatures of(
            PriceSeries prices, EngineSettings.RegimeRules rules, int tradingDaysPerYear) {
        double[] close = prices.close;
        double[] volatility =
                Indicators.realizedVolatility(close, rules.volatilityWindow(), tradingDaysPerYear);
        return new RegimeFeatures(
                Indicators.exponentialMean(close, rules.fastSpan(), rules.fastSpan()),
                Indicators.exponentialMean(close, rules.slowSpan(), rules.slowSpan()),
                // Half a window is enough to start, so that a short history still gets labels.
                Indicators.rollingMean(close, rules.trendWindow(), half(rules.trendWindow())),
                Indicators.rollingMean(close, rules.reclaimWindow(), half(rules.reclaimWindow())),
                volatility,
                Indicators.rollingRank(
                        volatility,
                        rules.volatilityLookback(),
                        Math.min(MIN_RANKED, rules.volatilityLookback())),
                Indicators.rollingZScore(prices.volume, rules.volumeWindow()));
    }

    private static int half(int window) {
        return Math.max(2, window / 2);
    }
}
