package com.thompgt.regime;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Objects;

/**
 * Tests the strategy in consecutive windows. Each has its own warm-up and its own fresh account,
 * and only the bars after the warm-up count.
 *
 * <p>This does not test the settings on unseen data. They were chosen on the same history, so every
 * window inherits that choice.
 */
public final class WalkForward {
    private final EngineSettings settings;
    private final Backtest backtest;

    public WalkForward(EngineSettings settings) {
        this.settings = Objects.requireNonNull(settings, "settings");
        this.backtest = new Backtest(settings);
        int needed = settings.regimeRules().warmupBars();
        // With less, the windows would run a different strategy from the full sample: one with a
        // shorter trend and a shorter volatility history.
        Require.that(
                settings.walkForward().warmupBars() >= needed,
                "Walk-forward needs at least " + needed + " warm-up bars");
    }

    /**
     * The joined test windows.
     *
     * @param firstBar position in the price series of the first tested bar
     * @param equity one continuous curve over the tested bars
     */
    public record Result(int firstBar, int windows, double[] equity) {
        public Result {
            equity = equity.clone();
        }

        @Override
        public double[] equity() {
            return equity.clone();
        }
    }

    /**
     * Tests from {@code start}, or from the first bar with a full warm-up before it if that is
     * later. Bars left over at the end that do not fill a window are not tested.
     */
    public Result run(PriceSeries prices, LocalDate start) {
        int warmup = settings.walkForward().warmupBars();
        int test = settings.walkForward().testBars();
        int firstBar = Math.max(warmup, prices.indexOf(start));

        List<double[]> windows = new ArrayList<>();
        for (int from = firstBar; from + test <= prices.size(); from += test) {
            PriceSeries window = prices.slice(from - warmup, from + test);
            windows.add(backtest.run(window).equity());
        }
        double[] joined = join(windows, warmup, test);
        return new Result(
                firstBar,
                windows.size(),
                Equity.rebase(joined, settings.account().startingBalance()));
    }

    /**
     * Compounds the windows. Each account starts afresh, so the raw values would jump where windows
     * meet. A window is measured from its last warm-up bar, to keep the return into its first
     * tested bar.
     */
    private double[] join(List<double[]> windows, int warmup, int test) {
        double[] joined = new double[windows.size() * test];
        double level = settings.account().startingBalance();
        int next = 0;
        for (double[] equity : windows) {
            double base = equity[warmup - 1];
            for (double value : Arrays.copyOfRange(equity, warmup, warmup + test)) {
                joined[next++] = value / base * level;
            }
            level = joined[next - 1];
        }
        return joined;
    }
}
