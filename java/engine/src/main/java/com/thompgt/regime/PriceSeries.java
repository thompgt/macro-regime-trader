package com.thompgt.regime;

import java.time.LocalDate;
import java.util.Arrays;
import java.util.List;

/**
 * Daily bars in date order, stored as one array per column.
 *
 * <p>Indicators read one column from end to end, so a {@code double[]} per column keeps those
 * numbers side by side in memory. A {@code List<Bar>} would follow a pointer for every one.
 */
public final class PriceSeries {
    private final LocalDate[] dates;
    // Shared inside the package without copying, and never changed after construction.
    final double[] high;
    final double[] low;
    final double[] close;
    final double[] volume;
    private final double[] cashRates;

    private PriceSeries(
            LocalDate[] dates,
            double[] high,
            double[] low,
            double[] close,
            double[] volume,
            double[] cashRates) {
        this.dates = dates;
        this.high = high;
        this.low = low;
        this.close = close;
        this.volume = volume;
        this.cashRates = cashRates;
    }

    /** Bars with no cash rate of their own, which use the rate in the settings. */
    public static PriceSeries of(List<Bar> bars) {
        double[] unknown = new double[bars.size()];
        Arrays.fill(unknown, Double.NaN);
        return of(bars, unknown);
    }

    /**
     * @param cashRates the yearly rate idle cash earned on each bar, or {@code NaN} if unknown
     */
    public static PriceSeries of(List<Bar> bars, double[] cashRates) {
        int size = bars.size();
        Require.that(cashRates.length == size, "There must be one cash rate for each bar");
        for (int t = 1; t < size; t++) {
            LocalDate previous = bars.get(t - 1).date();
            LocalDate date = bars.get(t).date();
            Require.that(
                    date.isAfter(previous), "Bar " + date + " does not come after " + previous);
        }
        for (double rate : cashRates) {
            Require.that(!Double.isInfinite(rate), "Cash rates must be finite or NaN");
        }
        return new PriceSeries(
                bars.stream().map(Bar::date).toArray(LocalDate[]::new),
                bars.stream().mapToDouble(Bar::high).toArray(),
                bars.stream().mapToDouble(Bar::low).toArray(),
                bars.stream().mapToDouble(Bar::close).toArray(),
                bars.stream().mapToDouble(Bar::volume).toArray(),
                cashRates.clone());
    }

    public int size() {
        return dates.length;
    }

    public LocalDate date(int t) {
        return dates[t];
    }

    public double close(int t) {
        return close[t];
    }

    /** The yearly rate cash earned on a bar, or {@code fallback} where it is unknown. */
    public double cashRate(int t, double fallback) {
        return Double.isNaN(cashRates[t]) ? fallback : cashRates[t];
    }

    /** Position of the first bar on or after {@code date}, or {@link #size()} if there is none. */
    public int indexOf(LocalDate date) {
        int found = Arrays.binarySearch(dates, date);
        return found >= 0 ? found : -found - 1;
    }

    /** The bars from {@code from} up to but not including {@code to}. */
    public PriceSeries slice(int from, int to) {
        return new PriceSeries(
                Arrays.copyOfRange(dates, from, to),
                Arrays.copyOfRange(high, from, to),
                Arrays.copyOfRange(low, from, to),
                Arrays.copyOfRange(close, from, to),
                Arrays.copyOfRange(volume, from, to),
                Arrays.copyOfRange(cashRates, from, to));
    }
}
