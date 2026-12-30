package com.thompgt.regime;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.OptionalDouble;

/**
 * Turns regimes into the exposure to aim for: none in a structural bear market, otherwise the base
 * exposure, cut back when volatility is above its target. It is never raised when volatility is
 * low, since quiet markets are the ones that end in a spike.
 */
public final class PositionSizer {
    // In rough markets the stop is placed closer.
    private static final double TIGHTER_STOP = 0.7;

    private final EngineSettings settings;

    public PositionSizer(EngineSettings settings) {
        this.settings = Objects.requireNonNull(settings, "settings");
    }

    /** One signal per bar, each using only that bar and earlier ones. */
    public List<Signal> signals(PriceSeries prices, List<Optional<Regime>> regimes) {
        Require.that(regimes.size() == prices.size(), "There must be one regime for each bar");
        double[] scale = volatilityScale(prices);
        double[] trueRange = trueRange(prices);
        List<Signal> signals = new ArrayList<>(prices.size());
        for (int t = 0; t < prices.size(); t++) {
            Optional<Regime> regime = regimes.get(t);
            double target = regime.isPresent() ? targetExposure(regime.get(), scale[t]) : 0;
            OptionalDouble stop =
                    target > 0
                            ? stopPrice(regime.get(), prices.close[t], trueRange[t])
                            : OptionalDouble.empty();
            signals.add(new Signal(prices.date(t), regime, target, stop));
        }
        return signals;
    }

    /** What to multiply exposure by, at most 1. {@code NaN} until volatility is known. */
    double[] volatilityScale(PriceSeries prices) {
        double[] volatility =
                Indicators.realizedVolatility(
                        prices.close,
                        settings.regimeRules().volatilityWindow(),
                        settings.account().tradingDaysPerYear());
        double target = settings.sizing().targetVolatility();
        // No movement at all gives no usable estimate, rather than an infinite scale.
        double[] raw = Arrays.stream(volatility).map(v -> v > 0 ? target / v : Double.NaN).toArray();
        double[] smooth = Indicators.exponentialMean(raw, settings.sizing().smoothingSpan(), 1);
        return Arrays.stream(smooth).map(s -> Math.min(s, 1)).toArray();
    }

    double[] trueRange(PriceSeries prices) {
        return Indicators.averageTrueRange(
                prices.high, prices.low, prices.close, settings.sizing().trueRangeWindow());
    }

    private double targetExposure(Regime regime, double scale) {
        return switch (regime) {
            case STRUCTURAL_BEAR -> 0;
            case SUSTAINED_BULL, VOLATILE_DISTRIBUTION, COMPRESSED_LIQUIDITY -> {
                // Before volatility is known, size without it.
                double known = Double.isNaN(scale) ? 1 : scale;
                EngineSettings.Sizing sizing = settings.sizing();
                yield Math.min(known * sizing.baseExposure(), sizing.maxExposure());
            }
        };
    }

    private OptionalDouble stopPrice(Regime regime, double close, double trueRange) {
        OptionalDouble multiple = settings.sizing().stopMultiple();
        if (multiple.isEmpty() || Double.isNaN(trueRange)) {
            return OptionalDouble.empty();
        }
        double distance =
                switch (regime) {
                    case VOLATILE_DISTRIBUTION, STRUCTURAL_BEAR ->
                            multiple.getAsDouble() * TIGHTER_STOP;
                    case SUSTAINED_BULL, COMPRESSED_LIQUIDITY -> multiple.getAsDouble();
                };
        return OptionalDouble.of(close - distance * trueRange);
    }
}
