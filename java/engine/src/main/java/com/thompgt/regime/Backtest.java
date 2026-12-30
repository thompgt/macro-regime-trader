package com.thompgt.regime;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.OptionalDouble;

/**
 * Runs the strategy over past bars: regime, size, risk check, broker.
 *
 * <p>A decision taken at one close trades at the next. Trading at the close that produced the
 * signal would use a price nobody could have acted on. The risk check follows the same rule, so a
 * crash is held to its close and the exit gets the next day's price.
 *
 * <p>Instances hold only settings, so one can serve many threads.
 */
public final class Backtest {
    private final EngineSettings settings;
    private final RegimeClassifier classifier;
    private final PositionSizer sizer;

    public Backtest(EngineSettings settings) {
        this.settings = Objects.requireNonNull(settings, "settings");
        this.classifier = new RegimeClassifier(settings);
        this.sizer = new PositionSizer(settings);
    }

    /** Simulates every bar, including those too early to have a regime. */
    public BacktestResult run(PriceSeries prices) {
        List<Optional<Regime>> regimes = classifier.classify(prices);
        List<Signal> signals = sizer.signals(prices, regimes);
        RiskManager risk = new RiskManager(settings.riskLimits());
        Broker broker = new Broker(settings.account());

        int size = prices.size();
        List<LocalDate> dates = new ArrayList<>(size);
        List<Fill> fills = new ArrayList<>(size);
        double[] equity = new double[size];
        double[] exposure = new double[size];
        int waitBars = 0;

        for (int t = 0; t < size; t++) {
            double target = 0;
            OptionalDouble stop = OptionalDouble.empty();
            if (t > 0) {
                Signal signal = signals.get(t - 1);
                // The first decision has no earlier day to compare with.
                double dayStart = equity[Math.max(0, t - 2)];
                RiskDecision decision = risk.decide(signal, dayStart, equity[t - 1]);
                if (waitBars > 0) {
                    waitBars--;
                } else {
                    target = decision.exposure();
                    stop = target > 0 ? signal.stopPrice() : stop;
                }
            }

            double price = prices.close(t);
            double cashRate = prices.cashRate(t, settings.account().cashRate());
            Fill fill = broker.step(prices.date(t), price, target, stop, cashRate);
            if (fill instanceof Fill.Sold sold && sold.reason() == Fill.SellReason.STOP_LOSS) {
                waitBars = settings.sizing().waitAfterStop();
            }

            dates.add(prices.date(t));
            fills.add(fill);
            equity[t] = broker.equity(price);
            exposure[t] = broker.exposure(price);
        }
        return new BacktestResult(dates, equity, exposure, regimes, fills);
    }

    /**
     * Simulates every bar but reports only from {@code start}, with equity beginning at the
     * starting balance. The earlier bars warm up the indicators, so the strategy is not compared
     * with a benchmark while it still has no regime.
     */
    public BacktestResult runFrom(PriceSeries prices, LocalDate start) {
        int from = prices.indexOf(start);
        Require.that(from < prices.size(), "There are no bars on or after " + start);
        return run(prices).reportFrom(from, settings.account().startingBalance());
    }
}
