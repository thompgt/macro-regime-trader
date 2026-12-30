package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.OptionalDouble;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;

class BacktestTest {
    private static final EngineSettings DEFAULTS = EngineSettings.defaults();
    private final Backtest backtest = new Backtest(DEFAULTS);

    /** Rises steadily, except for one loss on day 150. */
    private static PriceSeries withLoss(double logReturn) {
        return Paths.of(200, t -> t == 150 ? logReturn : 0.002 + 0.002 * Math.sin(t));
    }

    @Test
    void aSignalTradesAtTheNextClose() {
        BacktestResult result = backtest.run(Paths.rising(120));
        // Bar 99 is the first with a regime, so bar 100 is the first that can trade.
        assertTrue(result.regimes().get(98).isEmpty());
        assertTrue(result.regimes().get(99).isPresent());
        assertInstanceOf(Fill.Held.class, result.fills().get(99));
        assertInstanceOf(Fill.Bought.class, result.fills().get(100));
    }

    @Test
    void aCrashIsHeldToItsCloseAndSoldAtTheNext() {
        BacktestResult result = backtest.run(withLoss(-0.05));
        assertTrue(result.exposure()[150] > 1);
        assertInstanceOf(Fill.Sold.class, result.fills().get(151));
        assertEquals(0, result.exposure()[151]);
    }

    @Test
    void aHaltLastsItsFullLength() {
        double[] exposure = backtest.run(withLoss(-0.05)).exposure();
        // The bar that sells, then ten more to sit out.
        for (int t = 151; t <= 161; t++) {
            assertEquals(0, exposure[t], "bar " + t);
        }
        assertTrue(exposure[162] > 0);
    }

    @Test
    void anExtremeLossEndsTradingForGood() {
        BacktestResult result = backtest.run(withLoss(-0.5));
        assertTrue(
                IntStream.range(151, 200).allMatch(t -> result.exposure()[t] == 0),
                "still flat at the end");
    }

    @Test
    void aStopIsFollowedByAWait() {
        EngineSettings settings =
                new EngineSettings(
                        DEFAULTS.account(),
                        // Loose limits, so that only the stop acts.
                        new EngineSettings.RiskLimits(0.8, 10, 0.9),
                        DEFAULTS.regimeRules(),
                        new EngineSettings.Sizing(0.16, 1.6, 1, 10, 14, OptionalDouble.of(3), 5),
                        DEFAULTS.walkForward(),
                        200);
        BacktestResult result = new Backtest(settings).run(withLoss(-0.04));

        Fill.Sold sold = assertInstanceOf(Fill.Sold.class, result.fills().get(150));
        assertEquals(Fill.SellReason.STOP_LOSS, sold.reason());
        for (int t = 150; t <= 155; t++) {
            assertEquals(0, result.exposure()[t], "bar " + t);
        }
        assertTrue(result.exposure()[156] > 0);
    }

    @Test
    void reportStartsAtTheStartingBalance() {
        PriceSeries prices = Paths.rising(200);
        BacktestResult report = backtest.runFrom(prices, Paths.day(150));
        BacktestResult all = backtest.run(prices);

        assertEquals(50, report.size());
        assertEquals(Paths.day(150), report.dates().getFirst());
        assertEquals(100_000, report.equity()[0]);
        // Same account, only on another scale.
        assertEquals(
                all.equity()[199] / all.equity()[150],
                report.equity()[49] / report.equity()[0],
                1e-12);
        assertEquals(all.fills().subList(150, 200), report.fills());
    }

    @Test
    void refusesAStartAfterTheLastBar() {
        PriceSeries prices = Paths.rising(120);
        assertThrows(
                IllegalArgumentException.class, () -> backtest.runFrom(prices, Paths.day(120)));
    }

    @Test
    void handlesNoBarsAndOneBar() {
        assertEquals(0, backtest.run(PriceSeries.of(List.of())).size());
        assertInstanceOf(Fill.Held.class, backtest.run(Paths.rising(1)).fills().getFirst());
    }

    @Test
    void oneInstanceServesManyThreads() {
        PriceSeries prices = Reference.committed("cycles").prices();
        double[] expected = backtest.run(prices).equity();
        IntStream.range(0, 64)
                .parallel()
                .forEach(_ -> assertArrayEquals(expected, backtest.run(prices).equity()));
    }

    @Test
    void resultCannotBeChangedFromOutside() {
        BacktestResult result = backtest.run(Paths.rising(120));
        result.equity()[0] = -1;
        result.exposure()[0] = -1;
        assertEquals(100_000, result.equity()[0], 100);
        assertEquals(0, result.exposure()[0]);
    }

    @Test
    void resultNeedsColumnsOfOneLength() {
        assertThrows(
                IllegalArgumentException.class,
                () ->
                        new BacktestResult(
                                List.of(Paths.day(0)),
                                new double[2],
                                new double[1],
                                List.of(),
                                List.of()));
    }
}
