package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.Optional;
import java.util.function.IntToDoubleFunction;
import org.junit.jupiter.api.Test;

class RegimeClassifierTest {
    private final RegimeClassifier classifier = new RegimeClassifier(EngineSettings.defaults());

    /** A little noise lets volatility be ranked. */
    private static PriceSeries path(int size, IntToDoubleFunction dailyReturn) {
        return Paths.of(size, t -> dailyReturn.applyAsDouble(t) + 0.002 * Math.sin(t));
    }

    private Regime last(PriceSeries prices) {
        return classifier.classify(prices).getLast().orElseThrow();
    }

    @Test
    void steadyRiseIsABull() {
        assertEquals(Regime.SUSTAINED_BULL, last(path(300, t -> 0.002)));
    }

    @Test
    void steadyFallIsABear() {
        assertEquals(Regime.STRUCTURAL_BEAR, last(path(300, t -> -0.002)));
    }

    @Test
    void aSharpRecoveryLeavesTheBearBeforeTheTrendTurns() {
        PriceSeries prices = path(300, t -> t < 285 ? -0.003 : 0.015);
        double[] trend = Indicators.rollingMean(prices.close, 200, 100);
        assertTrue(prices.close(299) < trend[299], "still below its long-term mean");
        assertEquals(Regime.VOLATILE_DISTRIBUTION, last(prices));
    }

    @Test
    void aJumpInVolatilityEndsTheBull() {
        PriceSeries prices = path(300, t -> t < 280 ? 0.002 : t % 2 == 0 ? 0.03 : -0.025);
        assertEquals(Regime.VOLATILE_DISTRIBUTION, last(prices));
    }

    @Test
    void quietAndFlatIsCompressed() {
        // Swings early on, then almost nothing for a hundred days.
        PriceSeries prices =
                path(300, t -> t < 200 ? (t % 2 == 0 ? 0.012 : -0.0115) : 0.0001 - 0.0019 * Math.sin(t));
        assertEquals(Regime.COMPRESSED_LIQUIDITY, last(prices));
    }

    @Test
    void nothingIsLabelledBeforeThereIsEnoughHistory() {
        List<Optional<Regime>> regimes = classifier.classify(path(120, t -> 0.002));
        // Half the 200-bar trend window is the last requirement to be met.
        assertTrue(regimes.subList(0, 99).stream().allMatch(Optional::isEmpty));
        assertTrue(regimes.subList(99, 120).stream().allMatch(Optional::isPresent));
    }

    @Test
    void noBarsGiveNoRegimes() {
        assertEquals(List.of(), classifier.classify(PriceSeries.of(List.of())));
    }
}
