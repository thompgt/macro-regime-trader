package com.thompgt.regime;

import java.util.Arrays;

/** Simple strategies to compare against. */
public enum Benchmark {
    /** Buys once and never sells. */
    BUY_AND_HOLD {
        @Override
        double[] simulate(PriceSeries prices, EngineSettings settings) {
            EngineSettings.Account account = settings.account();
            double shares =
                    account.startingBalance() * (1 - account.slippage()) / prices.close[0];
            return Arrays.stream(prices.close).map(close -> shares * close).toArray();
        }
    },

    /**
     * Holds the asset while the last close was above its long moving average, and cash otherwise.
     * The cash earns interest, as the strategy's does, so neither is paid for something the other
     * is not.
     */
    MOVING_AVERAGE {
        @Override
        double[] simulate(PriceSeries prices, EngineSettings settings) {
            EngineSettings.Account account = settings.account();
            int window = settings.benchmarkAverageWindow();
            double[] average = Indicators.rollingMean(prices.close, window, window);
            double[] equity = new double[prices.size()];
            double cash = account.startingBalance();
            double shares = 0;
            for (int t = 0; t < prices.size(); t++) {
                double price = prices.close[t];
                if (cash > 0) {
                    double rate = prices.cashRate(t, account.cashRate());
                    cash *= 1 + rate / account.tradingDaysPerYear();
                }
                boolean invested = t > 0 && prices.close[t - 1] > average[t - 1];
                double held = shares * price;
                double change = (invested ? cash + held : 0) - held;
                if (Math.abs(change) > SMALLEST_CHANGE) {
                    double fillPrice = price * (1 + Math.signum(change) * account.slippage());
                    cash -= change;
                    shares += change / fillPrice;
                }
                equity[t] = cash + shares * price;
            }
            return equity;
        }
    };

    private static final double SMALLEST_CHANGE = 1e-9;

    abstract double[] simulate(PriceSeries prices, EngineSettings settings);

    /**
     * Equity for {@code length} bars from {@code from}, beginning at the starting balance. The bars
     * before {@code from} are simulated too, so that a benchmark gets the same warm-up as the
     * strategy.
     */
    public double[] equity(PriceSeries prices, EngineSettings settings, int from, int length) {
        if (length == 0) {
            return new double[0];
        }
        double[] all = simulate(prices, settings);
        return Equity.rebase(
                Arrays.copyOfRange(all, from, from + length),
                settings.account().startingBalance());
    }
}
