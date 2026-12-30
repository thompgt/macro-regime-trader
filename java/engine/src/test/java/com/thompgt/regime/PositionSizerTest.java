package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.LocalDate;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import java.util.OptionalDouble;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.EnumSource;

class PositionSizerTest {
    private static final EngineSettings DEFAULTS = EngineSettings.defaults();

    /** Alternates up and down by the given fraction, with a range of 2 each day. */
    private static PriceSeries swinging(double move) {
        return PriceSeries.of(
                IntStream.range(0, 60)
                        .mapToObj(
                                t -> {
                                    double close = t % 2 == 0 ? 100 : 100 * (1 + move);
                                    return new Bar(
                                            LocalDate.EPOCH.plusDays(t),
                                            close,
                                            close + 1,
                                            close - 1,
                                            close,
                                            1);
                                })
                        .toList());
    }

    private static Signal last(EngineSettings settings, PriceSeries prices, Regime regime) {
        return new PositionSizer(settings)
                .signals(prices, Collections.nCopies(prices.size(), Optional.of(regime)))
                .getLast();
    }

    private static EngineSettings with(double base, double max, OptionalDouble stop) {
        return new EngineSettings(
                DEFAULTS.account(),
                DEFAULTS.riskLimits(),
                DEFAULTS.regimeRules(),
                new EngineSettings.Sizing(0.16, max, base, 10, 14, stop, 5),
                DEFAULTS.walkForward(),
                200);
    }

    @ParameterizedTest
    @EnumSource
    void onlyABearMarketIsAvoided(Regime regime) {
        double exposure = last(DEFAULTS, swinging(0.0001), regime).targetExposure();
        assertEquals(regime == Regime.STRUCTURAL_BEAR ? 0 : 1.5, exposure);
    }

    @Test
    void calmMarketsDoNotRaiseExposureAndWildOnesCutIt() {
        assertEquals(1.5, last(DEFAULTS, swinging(0.0001), Regime.SUSTAINED_BULL).targetExposure());
        double wild = last(DEFAULTS, swinging(0.05), Regime.SUSTAINED_BULL).targetExposure();
        assertTrue(wild > 0 && wild < 0.5, "was " + wild);
    }

    @Test
    void exposureIsCapped() {
        EngineSettings settings = with(3, 1.6, OptionalDouble.empty());
        assertEquals(1.6, last(settings, swinging(0.0001), Regime.SUSTAINED_BULL).targetExposure());
    }

    @Test
    void unmovedPricesAreSizedWithoutVolatility() {
        assertEquals(1.5, last(DEFAULTS, swinging(0), Regime.SUSTAINED_BULL).targetExposure());
    }

    @Test
    void noRegimeMeansNoPosition() {
        PriceSeries prices = swinging(0);
        List<Optional<Regime>> unknown = Collections.nCopies(prices.size(), Optional.empty());
        List<Signal> signals = new PositionSizer(DEFAULTS).signals(prices, unknown);
        assertTrue(signals.stream().allMatch(s -> s.targetExposure() == 0));
    }

    // The daily range is 2, so a multiple of 5 puts the stop 10 away, or 7 when tightened.
    @ParameterizedTest
    @CsvSource({
        "SUSTAINED_BULL, 90",
        "COMPRESSED_LIQUIDITY, 90",
        "VOLATILE_DISTRIBUTION, 93",
    })
    void stopIsCloserInRoughMarkets(Regime regime, double expected) {
        Signal signal = last(with(1, 1, OptionalDouble.of(5)), swinging(0), regime);
        assertEquals(expected, signal.stopPrice().orElseThrow(), 1e-9);
    }

    @Test
    void thereIsNoStopWhenFlatOrSwitchedOffOrTooEarly() {
        EngineSettings withStop = with(1, 1, OptionalDouble.of(5));
        PriceSeries prices = swinging(0);
        assertTrue(last(withStop, prices, Regime.STRUCTURAL_BEAR).stopPrice().isEmpty());
        assertTrue(last(DEFAULTS, prices, Regime.SUSTAINED_BULL).stopPrice().isEmpty());
        assertTrue(
                last(withStop, prices.slice(0, 13), Regime.SUSTAINED_BULL).stopPrice().isEmpty());
    }

    @Test
    void needsOneRegimePerBar() {
        PositionSizer sizer = new PositionSizer(DEFAULTS);
        assertThrows(
                IllegalArgumentException.class, () -> sizer.signals(swinging(0), List.of()));
    }
}
