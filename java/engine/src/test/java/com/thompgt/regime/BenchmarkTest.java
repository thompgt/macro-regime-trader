package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class BenchmarkTest {
    /** A two-bar average, 1000 in cash, 10% interest a day while in cash. */
    private static EngineSettings settings(double slippage) {
        EngineSettings defaults = EngineSettings.defaults();
        return new EngineSettings(
                new EngineSettings.Account(1000, slippage, 0.1, 0.1, 1, 0.25),
                defaults.riskLimits(),
                defaults.regimeRules(),
                defaults.sizing(),
                defaults.walkForward(),
                2);
    }

    /** Closes of 100, 110, 121, 60.5 and 60.5. */
    private static final PriceSeries PRICES =
            Paths.of(5, t -> Math.log(new double[] {1, 1.1, 1.1, 0.5, 1}[t]));

    @Test
    void buyAndHoldFollowsThePrice() {
        assertArrayEquals(
                new double[] {1000, 1100, 1210, 605, 605},
                Benchmark.BUY_AND_HOLD.equity(PRICES, settings(0), 0, 5),
                1e-9);
    }

    @Test
    void buyAndHoldPaysSlippageOnce() {
        assertEquals(990, Benchmark.BUY_AND_HOLD.simulate(PRICES, settings(0.01))[0], 1e-9);
    }

    @Test
    void movingAverageActsOneBarLateAndEarnsInterestInCash() {
        // Two days of interest, then invested from the third bar, because the second closed above
        // its average. The crash is held to its close, and sold on the fifth bar.
        double invested = 1000 * 1.1 * 1.1 * 1.1;
        assertArrayEquals(
                new double[] {1100, 1210, invested, invested / 2, invested / 2},
                Benchmark.MOVING_AVERAGE.simulate(PRICES, settings(0)),
                1e-9);
    }

    @Test
    void movingAveragePaysSlippageBothWays() {
        double[] equity = Benchmark.MOVING_AVERAGE.simulate(PRICES, settings(0.01));
        double atPurchase = 1000 * 1.1 * 1.1 * 1.1 / 1.01;
        assertEquals(atPurchase, equity[2], 1e-9);
    }

    @Test
    void reportIsScaledToTheStartingBalance() {
        assertArrayEquals(
                new double[] {1000, 500},
                Benchmark.BUY_AND_HOLD.equity(PRICES, settings(0), 2, 2),
                1e-9);
    }

    @Test
    void nothingToReport() {
        for (Benchmark benchmark : Benchmark.values()) {
            assertEquals(0, benchmark.equity(PRICES, settings(0), 5, 0).length);
        }
    }
}
