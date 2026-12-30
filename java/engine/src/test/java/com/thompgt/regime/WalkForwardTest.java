package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.util.Arrays;
import org.junit.jupiter.api.Test;

/** The default windows are 300 bars of warm-up and 60 tested. */
class WalkForwardTest {
    private static final EngineSettings DEFAULTS = EngineSettings.defaults();
    private final WalkForward walkForward = new WalkForward(DEFAULTS);

    @Test
    void testsWholeWindowsOnly() {
        WalkForward.Result result = walkForward.run(Paths.rising(300 + 60 + 60 + 59), Paths.day(0));
        assertEquals(300, result.firstBar());
        assertEquals(2, result.windows());
        assertEquals(120, result.equity().length);
        assertEquals(100_000, result.equity()[0]);
    }

    @Test
    void beginsAtTheRequestedDate() {
        assertEquals(310, walkForward.run(Paths.rising(400), Paths.day(310)).firstBar());
    }

    @Test
    void tooFewBarsGiveNoWindows() {
        WalkForward.Result result = walkForward.run(Paths.rising(359), Paths.day(0));
        assertEquals(0, result.windows());
        assertEquals(0, result.equity().length);
        assertEquals(0, walkForward.run(Paths.rising(500), Paths.day(900)).windows());
    }

    @Test
    void windowsJoinWithoutAJump() {
        PriceSeries prices = Reference.committed("cycles").prices();
        double[] joined = walkForward.run(prices, Paths.day(0)).equity();

        // The return across the seam must be the second window's own return into its first bar.
        double[] second = new Backtest(DEFAULTS).run(prices.slice(60, 420)).equity();
        assertEquals(second[300] / second[299], joined[60] / joined[59], 1e-12);
    }

    @Test
    void oneWindowIsAPlainBacktestOfItsBars() {
        PriceSeries prices = Reference.committed("cycles").prices().slice(0, 360);
        double[] plain = new Backtest(DEFAULTS).run(prices).equity();
        double[] expected = Equity.rebase(Arrays.copyOfRange(plain, 300, 360), 100_000);
        assertArrayEquals(expected, walkForward.run(prices, Paths.day(0)).equity(), 1e-6);
    }

    @Test
    void refusesAWarmupShorterThanTheIndicatorsNeed() {
        EngineSettings settings =
                new EngineSettings(
                        DEFAULTS.account(),
                        DEFAULTS.riskLimits(),
                        DEFAULTS.regimeRules(),
                        DEFAULTS.sizing(),
                        new EngineSettings.WalkForward(271, 60),
                        200);
        assertThrows(IllegalArgumentException.class, () -> new WalkForward(settings));
    }
}
