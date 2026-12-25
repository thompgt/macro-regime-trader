package com.thompgt.regime;

import java.util.Arrays;

/**
 * Indicators over a column of daily values.
 *
 * <p>Each result lines up with its input, and element {@code t} uses only values up to {@code t}.
 * Elements without enough history are {@code NaN}.
 */
public final class Indicators {
    private Indicators() {}

    /** Annualized standard deviation of the last {@code window} daily log returns. */
    public static double[] realizedVolatility(double[] close, int window, int tradingDaysPerYear) {
        if (window < 2) {
            throw new IllegalArgumentException("window must be at least 2, but was " + window);
        }
        if (tradingDaysPerYear < 1) {
            throw new IllegalArgumentException(
                    "tradingDaysPerYear must be at least 1, but was " + tradingDaysPerYear);
        }
        // returns[t] is the return into bar t, so the first bar has none.
        double[] returns = new double[close.length];
        for (int t = 1; t < close.length; t++) {
            returns[t] = Math.log(close[t]) - Math.log(close[t - 1]);
        }

        double[] volatility = new double[close.length];
        Arrays.fill(volatility, Double.NaN);
        double annualize = Math.sqrt(tradingDaysPerYear);
        // Each window is summed afresh. A running total would be faster, but it carries
        // rounding error out of a crash into the quiet days after it.
        for (int t = window; t < close.length; t++) {
            volatility[t] = standardDeviation(returns, t - window + 1, t + 1) * annualize;
        }
        return volatility;
    }

    /** Divides by n, not n - 1, as the Python engine does for indicators. */
    private static double standardDeviation(double[] values, int from, int to) {
        int n = to - from;
        double sum = 0;
        for (int i = from; i < to; i++) {
            sum += values[i];
        }
        double mean = sum / n;
        double squares = 0;
        for (int i = from; i < to; i++) {
            double deviation = values[i] - mean;
            squares += deviation * deviation;
        }
        return Math.sqrt(squares / n);
    }
}
