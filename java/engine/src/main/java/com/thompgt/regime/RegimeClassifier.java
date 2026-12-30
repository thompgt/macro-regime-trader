package com.thompgt.regime;

import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.Optional;

/**
 * Labels each bar with a {@link Regime}, from its trend and how its volatility ranks against the
 * past year.
 */
public final class RegimeClassifier {
    // A smaller gap between the fast and slow means counts as flat.
    private static final double FLAT_MOMENTUM = 0.002;
    // Volume this many deviations above its mean counts as expanding.
    private static final double EXPANDING_VOLUME = 0.25;

    private final EngineSettings.RegimeRules rules;
    private final int tradingDaysPerYear;

    public RegimeClassifier(EngineSettings settings) {
        this.rules = Objects.requireNonNull(settings, "settings").regimeRules();
        this.tradingDaysPerYear = settings.account().tradingDaysPerYear();
    }

    /** One entry per bar, empty where there is too little history to tell. */
    public List<Optional<Regime>> classify(PriceSeries prices) {
        RegimeFeatures features = RegimeFeatures.of(prices, rules, tradingDaysPerYear);
        List<Optional<Regime>> regimes = new ArrayList<>(prices.size());
        for (int t = 0; t < prices.size(); t++) {
            regimes.add(classify(prices.close[t], features, t));
        }
        return regimes;
    }

    private Optional<Regime> classify(double close, RegimeFeatures features, int t) {
        double slow = features.slowMean()[t];
        double momentum = (features.fastMean()[t] - slow) / slow;
        double trendGap = close / features.trendMean()[t] - 1;
        double rank = features.volatilityRank()[t];
        if (Double.isNaN(momentum) || Double.isNaN(trendGap) || Double.isNaN(rank)) {
            return Optional.empty();
        }

        // The order matters: the first match wins.
        boolean aboveTrend = trendGap > 0;
        if (!aboveTrend && !reclaimed(close, features.reclaimMean(), t)) {
            return Optional.of(Regime.STRUCTURAL_BEAR);
        }
        if (aboveTrend && momentum > FLAT_MOMENTUM && rank <= rules.highVolatilityRank()) {
            return Optional.of(Regime.SUSTAINED_BULL);
        }
        boolean expanding = features.volumeZScore()[t] > EXPANDING_VOLUME;
        if (rank < rules.lowVolatilityRank() && !expanding && momentum >= -FLAT_MOMENTUM) {
            return Optional.of(Regime.COMPRESSED_LIQUIDITY);
        }
        return Optional.of(Regime.VOLATILE_DISTRIBUTION);
    }

    /**
     * Whether price is above a short mean that is itself rising. This lets the strategy back in
     * during a fast recovery, long before the price is above its long-term mean again.
     */
    private static boolean reclaimed(double close, double[] mean, int t) {
        return t > 0 && close > mean[t] && mean[t] > mean[t - 1];
    }
}
