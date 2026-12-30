package com.thompgt.regime;

import java.time.LocalDate;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;

/**
 * What happened on each bar of a simulation. Every list and array has one entry per bar.
 *
 * @param equity account value at each close
 * @param exposure fraction of equity held after each close
 */
public record BacktestResult(
        List<LocalDate> dates,
        double[] equity,
        double[] exposure,
        List<Optional<Regime>> regimes,
        List<Fill> fills) {

    public BacktestResult {
        int size = dates.size();
        Require.that(
                equity.length == size
                        && exposure.length == size
                        && regimes.size() == size
                        && fills.size() == size,
                "Every column needs one entry for each of the " + size + " dates");
        dates = List.copyOf(dates);
        equity = equity.clone();
        exposure = exposure.clone();
        regimes = List.copyOf(regimes);
        fills = List.copyOf(fills);
    }

    @Override
    public double[] equity() {
        return equity.clone();
    }

    @Override
    public double[] exposure() {
        return exposure.clone();
    }

    public int size() {
        return dates.size();
    }

    /** The bars from {@code from} on, with equity scaled to begin at {@code startingBalance}. */
    BacktestResult reportFrom(int from, double startingBalance) {
        int to = size();
        return new BacktestResult(
                dates.subList(from, to),
                Equity.rebase(Arrays.copyOfRange(equity, from, to), startingBalance),
                Arrays.copyOfRange(exposure, from, to),
                regimes.subList(from, to),
                fills.subList(from, to));
    }
}
