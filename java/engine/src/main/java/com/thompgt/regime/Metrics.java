package com.thompgt.regime;

/**
 * Headline figures for one equity curve.
 *
 * @param totalReturn 0.5 means a gain of 50%
 * @param sharpe yearly return above cash, divided by its volatility
 * @param maxDrawdown largest fall from a peak, as a negative fraction
 * @param winRate fraction of days that gained. It counts days, not trades.
 */
public record Metrics(double totalReturn, double sharpe, double maxDrawdown, double winRate) {

    /**
     * @param cashRates yearly rate cash earned on each bar of the curve. The Sharpe ratio subtracts
     *     it, so that interest on idle cash does not pass for skill.
     */
    public static Metrics of(double[] equity, double[] cashRates, int tradingDaysPerYear) {
        Require.that(cashRates.length == equity.length, "There must be one cash rate per bar");
        int returns = equity.length - 1;
        if (returns < 1) {
            return new Metrics(0, 0, 0, 0);
        }

        double[] excess = new double[returns];
        int gains = 0;
        double peak = equity[0];
        double drawdown = 0;
        for (int t = 1; t <= returns; t++) {
            double change = equity[t] / equity[t - 1] - 1;
            excess[t - 1] = change - cashRates[t] / tradingDaysPerYear;
            if (change > 0) {
                gains++;
            }
            peak = Math.max(peak, equity[t]);
            drawdown = Math.min(drawdown, equity[t] / peak - 1);
        }
        return new Metrics(
                equity[returns] / equity[0] - 1,
                sharpe(excess, tradingDaysPerYear),
                drawdown,
                (double) gains / returns);
    }

    /** The rates {@link #of} needs for {@code length} bars from {@code from}. */
    public static double[] cashRates(
            PriceSeries prices, EngineSettings settings, int from, int length) {
        double[] rates = new double[length];
        for (int i = 0; i < length; i++) {
            rates[i] = prices.cashRate(from + i, settings.account().cashRate());
        }
        return rates;
    }

    /** Divides by n - 1, unlike the indicators, as the Python engine does. */
    private static double sharpe(double[] excess, int tradingDaysPerYear) {
        if (excess.length < 2) {
            return 0;
        }
        double sum = 0;
        for (double value : excess) {
            sum += value;
        }
        double mean = sum / excess.length;
        double squares = 0;
        for (double value : excess) {
            squares += (value - mean) * (value - mean);
        }
        double deviation = Math.sqrt(squares / (excess.length - 1));
        return deviation == 0 ? 0 : mean / deviation * Math.sqrt(tradingDaysPerYear);
    }
}
