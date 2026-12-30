package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;

class MetricsTest {
    private static Metrics of(double... equity) {
        return Metrics.of(equity, new double[equity.length], 4);
    }

    @Test
    void workedExample() {
        Metrics metrics = of(100, 110, 99, 99);
        assertEquals(-0.01, metrics.totalReturn(), 1e-12);
        assertEquals(-0.1, metrics.maxDrawdown(), 1e-12);
        // One gain in three days; an unchanged day is not a gain.
        assertEquals(1.0 / 3, metrics.winRate(), 1e-12);
        // Returns of 10%, -10% and 0 average to nothing.
        assertEquals(0, metrics.sharpe(), 1e-12);
    }

    @Test
    void sharpeSubtractsCashAndDividesByNMinusOne() {
        // Returns of 20% and 10%, less 5% a day: mean 0.10, deviation 0.0707, times sqrt(4).
        Metrics metrics = Metrics.of(new double[] {100, 120, 132}, new double[] {9, 0.2, 0.2}, 4);
        assertEquals(2 * 0.10 / Math.sqrt(0.005), metrics.sharpe(), 1e-9);
    }

    @Test
    void drawdownIsZeroWhenNothingWasLost() {
        assertEquals(0, of(100, 101, 102).maxDrawdown());
    }

    @Test
    void curvesTooShortToMeasureGiveZeros() {
        Metrics zero = new Metrics(0, 0, 0, 0);
        assertEquals(zero, of());
        assertEquals(zero, of(100));
        assertEquals(0, of(100, 150).sharpe());
        assertEquals(0.5, of(100, 150).totalReturn());
    }

    @Test
    void anUnmovedCurveHasNoSharpe() {
        assertEquals(0, of(100, 100, 100).sharpe());
    }

    @Test
    void needsOneCashRatePerBar() {
        assertThrows(
                IllegalArgumentException.class,
                () -> Metrics.of(new double[3], new double[2], 252));
    }

    @Test
    void cashRatesFallBackToTheSettings() {
        Bar first = new Bar(LocalDate.EPOCH, 1, 1, 1, 1, 0);
        Bar second = new Bar(LocalDate.EPOCH.plusDays(1), 1, 1, 1, 1, 0);
        PriceSeries prices =
                PriceSeries.of(List.of(first, second), new double[] {0.04, Double.NaN});
        assertArrayEquals(
                new double[] {0.04, 0.02},
                Metrics.cashRates(prices, EngineSettings.defaults(), 0, 2));
    }

    @Test
    void rebasingLeavesEmptyAndZeroCurvesAlone() {
        assertEquals(0, Equity.rebase(new double[0], 100).length);
        assertArrayEquals(new double[] {0, 5}, Equity.rebase(new double[] {0, 5}, 100));
    }
}
