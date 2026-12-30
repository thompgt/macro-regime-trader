package com.thompgt.regime;

import java.util.Arrays;

/**
 * Indicators over a column of daily values.
 *
 * <p>Each result lines up with its input, and element {@code t} uses only values up to {@code t}.
 * Elements without enough history are {@code NaN}.
 *
 * <p>Every rolling window is worked out afresh. A running total would be faster, but it carries
 * rounding error out of a crash into the quiet days after it.
 */
public final class Indicators {
    private Indicators() {}

    /** Mean of the last {@code window} values, or of fewer once there are {@code minimum}. */
    public static double[] rollingMean(double[] values, int window, int minimum) {
        requireWindow(window, minimum);
        double[] result = missing(values.length);
        for (int t = minimum - 1; t < values.length; t++) {
            result[t] = mean(values, Math.max(0, t - window + 1), t + 1);
        }
        return result;
    }

    /**
     * Exponentially weighted mean, starting from the first value and hidden until {@code minimum}
     * values have been seen.
     *
     * <p>A missing value repeats the last mean, and still ages it: the next value counts for more.
     */
    public static double[] exponentialMean(double[] values, int span, int minimum) {
        requireWindow(span, 1);
        double alpha = 2.0 / (span + 1);
        double[] result = missing(values.length);
        double mean = Double.NaN;
        double weight = 1;
        int seen = 0;
        for (int t = 0; t < values.length; t++) {
            boolean known = !Double.isNaN(values[t]);
            if (known) {
                seen++;
            }
            if (Double.isNaN(mean)) {
                mean = values[t];
            } else {
                weight *= 1 - alpha;
                if (known) {
                    mean = (weight * mean + alpha * values[t]) / (weight + alpha);
                    weight = 1;
                }
            }
            if (seen >= minimum) {
                result[t] = mean;
            }
        }
        return result;
    }

    /** Annualized standard deviation of the last {@code window} daily log returns. */
    public static double[] realizedVolatility(double[] close, int window, int tradingDaysPerYear) {
        requireWindow(window, 2);
        Require.atLeast(tradingDaysPerYear, 1, "tradingDaysPerYear");
        // returns[t] is the return into bar t, so the first bar has none.
        double[] returns = new double[close.length];
        for (int t = 1; t < close.length; t++) {
            returns[t] = Math.log(close[t]) - Math.log(close[t - 1]);
        }

        double[] result = missing(close.length);
        double annualize = Math.sqrt(tradingDaysPerYear);
        for (int t = window; t < close.length; t++) {
            result[t] = standardDeviation(returns, t - window + 1, t + 1) * annualize;
        }
        return result;
    }

    /**
     * Where each value ranks among the known values of its window, from just above 0 to 1. Equal
     * values share the average of their ranks.
     */
    public static double[] rollingRank(double[] values, int window, int minimum) {
        requireWindow(window, minimum);
        double[] result = missing(values.length);
        for (int t = 0; t < values.length; t++) {
            if (Double.isNaN(values[t])) {
                continue;
            }
            int known = 0;
            int below = 0;
            int equal = 0;
            for (int i = Math.max(0, t - window + 1); i <= t; i++) {
                if (Double.isNaN(values[i])) {
                    continue;
                }
                known++;
                if (values[i] < values[t]) {
                    below++;
                } else if (values[i] == values[t]) {
                    equal++;
                }
            }
            if (known >= minimum) {
                result[t] = (below + (equal + 1) / 2.0) / known;
            }
        }
        return result;
    }

    /** Distance from the window's mean in standard deviations, or {@code NaN} if all are equal. */
    public static double[] rollingZScore(double[] values, int window) {
        requireWindow(window, 2);
        double[] result = missing(values.length);
        for (int t = window - 1; t < values.length; t++) {
            int from = t - window + 1;
            double deviation = standardDeviation(values, from, t + 1);
            if (deviation > 0) {
                result[t] = (values[t] - mean(values, from, t + 1)) / deviation;
            }
        }
        return result;
    }

    /** Mean true range: the day's high to low, widened to reach the previous close. */
    public static double[] averageTrueRange(
            double[] high, double[] low, double[] close, int window) {
        double[] range = new double[close.length];
        for (int t = 0; t < close.length; t++) {
            range[t] = high[t] - low[t];
            if (t > 0) {
                double toHigh = Math.abs(high[t] - close[t - 1]);
                double toLow = Math.abs(low[t] - close[t - 1]);
                range[t] = Math.max(range[t], Math.max(toHigh, toLow));
            }
        }
        return rollingMean(range, window, window);
    }

    private static double mean(double[] values, int from, int to) {
        double sum = 0;
        boolean allEqual = true;
        for (int i = from; i < to; i++) {
            sum += values[i];
            allEqual &= values[i] == values[from];
        }
        // Adding up equal values can miss by a rounding error, which would make a price that has
        // not moved look above or below its own average.
        return allEqual ? values[from] : sum / (to - from);
    }

    /** Divides by n, not n - 1, as the Python engine does for indicators. */
    private static double standardDeviation(double[] values, int from, int to) {
        double mean = mean(values, from, to);
        double squares = 0;
        for (int i = from; i < to; i++) {
            double deviation = values[i] - mean;
            squares += deviation * deviation;
        }
        return Math.sqrt(squares / (to - from));
    }

    private static double[] missing(int size) {
        double[] result = new double[size];
        Arrays.fill(result, Double.NaN);
        return result;
    }

    private static void requireWindow(int window, int minimum) {
        Require.atLeast(minimum, 1, "minimum");
        Require.atLeast(window, minimum, "window");
    }
}
