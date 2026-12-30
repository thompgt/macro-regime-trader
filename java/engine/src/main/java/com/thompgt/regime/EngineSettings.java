package com.thompgt.regime;

import java.util.Objects;
import java.util.OptionalDouble;

/**
 * Every number the engine can be tuned with. The reasons for the default values are in the Python
 * engine's {@code config.py}, and a test keeps the two sets of defaults equal.
 *
 * <p>Three Python options are absent: the volatility forecast and the yield curve rule, which
 * failed their tests and are off by default, and the Donchian window, which only affects a note.
 */
public record EngineSettings(
        Account account,
        RiskLimits riskLimits,
        RegimeRules regimeRules,
        Sizing sizing,
        WalkForward walkForward,
        int benchmarkAverageWindow) {

    public EngineSettings {
        Objects.requireNonNull(account, "account");
        Objects.requireNonNull(riskLimits, "riskLimits");
        Objects.requireNonNull(regimeRules, "regimeRules");
        Objects.requireNonNull(sizing, "sizing");
        Objects.requireNonNull(walkForward, "walkForward");
        Require.atLeast(benchmarkAverageWindow, 1, "benchmarkAverageWindow");
    }

    public static EngineSettings defaults() {
        return new EngineSettings(
                new Account(100_000, 0.0004, 0.05, 0.02, 252, 0.25),
                new RiskLimits(0.04, 10, 0.50),
                new RegimeRules(20, 50, 20, 200, 20, 20, 252, 0.80, 0.35),
                new Sizing(0.16, 1.6, 1.5, 10, 14, OptionalDouble.empty(), 5),
                new WalkForward(300, 60),
                200);
    }

    /**
     * @param slippage fraction of the price lost on each trade
     * @param marginRate yearly interest on borrowed cash, when the cash rate is {@code cashRate}
     * @param cashRate yearly interest on idle cash, for bars that have no rate of their own
     * @param rebalanceBand how far exposure may drift from its target before the broker trades
     */
    public record Account(
            double startingBalance,
            double slippage,
            double marginRate,
            double cashRate,
            int tradingDaysPerYear,
            double rebalanceBand) {
        public Account {
            Require.positive(startingBalance, "startingBalance");
            Require.that(slippage >= 0 && slippage < 1, "slippage must be from 0 to below 1");
            Require.between0And1(marginRate, "marginRate");
            Require.that(cashRate > -1 && cashRate <= 1, "cashRate must be above -1, at most 1");
            Require.atLeast(tradingDaysPerYear, 1, "tradingDaysPerYear");
            Require.notNegative(rebalanceBand, "rebalanceBand");
        }
    }

    /**
     * @param haltLoss one-day loss that stops trading for {@code haltBars}
     * @param lockDrawdown fall from the peak that stops trading for good
     */
    public record RiskLimits(double haltLoss, int haltBars, double lockDrawdown) {
        public RiskLimits {
            Require.fraction(haltLoss, "haltLoss");
            Require.atLeast(haltBars, 1, "haltBars");
            Require.fraction(lockDrawdown, "lockDrawdown");
            Require.that(
                    haltLoss < lockDrawdown,
                    "haltLoss must be below lockDrawdown, or the lock comes before the halt");
        }
    }

    public record RegimeRules(
            int fastSpan,
            int slowSpan,
            int volumeWindow,
            int trendWindow,
            int reclaimWindow,
            int volatilityWindow,
            int volatilityLookback,
            double highVolatilityRank,
            double lowVolatilityRank) {
        public RegimeRules {
            Require.atLeast(fastSpan, 1, "fastSpan");
            Require.atLeast(slowSpan, 2, "slowSpan");
            Require.atLeast(volumeWindow, 2, "volumeWindow");
            Require.atLeast(trendWindow, 2, "trendWindow");
            Require.atLeast(reclaimWindow, 2, "reclaimWindow");
            Require.atLeast(volatilityWindow, 2, "volatilityWindow");
            Require.atLeast(volatilityLookback, 2, "volatilityLookback");
            Require.between0And1(highVolatilityRank, "highVolatilityRank");
            Require.between0And1(lowVolatilityRank, "lowVolatilityRank");
            Require.that(fastSpan < slowSpan, "fastSpan must be below slowSpan");
            Require.that(
                    lowVolatilityRank < highVolatilityRank,
                    "lowVolatilityRank must be below highVolatilityRank");
        }

        /**
         * Bars needed before every feature uses its full window. With fewer, the engine still
         * labels bars, but from a shorter average and a shorter volatility history.
         */
        public int warmupBars() {
            int averages = Math.max(Math.max(slowSpan, trendWindow), reclaimWindow);
            return Math.max(
                    Math.max(averages, volumeWindow), volatilityWindow + volatilityLookback);
        }
    }

    /**
     * @param stopMultiple distance of the trailing stop in average true ranges, or empty for no
     *     stop
     * @param waitAfterStop bars to stay out after the stop has sold
     */
    public record Sizing(
            double targetVolatility,
            double maxExposure,
            double baseExposure,
            int smoothingSpan,
            int trueRangeWindow,
            OptionalDouble stopMultiple,
            int waitAfterStop) {
        public Sizing {
            Require.positive(targetVolatility, "targetVolatility");
            Require.positive(maxExposure, "maxExposure");
            Require.positive(baseExposure, "baseExposure");
            Require.atLeast(smoothingSpan, 1, "smoothingSpan");
            Require.atLeast(trueRangeWindow, 1, "trueRangeWindow");
            stopMultiple.ifPresent(multiple -> Require.positive(multiple, "stopMultiple"));
            Require.atLeast(waitAfterStop, 0, "waitAfterStop");
        }
    }

    public record WalkForward(int warmupBars, int testBars) {
        public WalkForward {
            Require.atLeast(warmupBars, 1, "warmupBars");
            Require.atLeast(testBars, 1, "testBars");
        }
    }
}
