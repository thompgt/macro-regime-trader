package com.thompgt.regime.bench;

import com.thompgt.regime.Backtest;
import com.thompgt.regime.BacktestResult;
import com.thompgt.regime.Bar;
import com.thompgt.regime.EngineSettings;
import com.thompgt.regime.Indicators;
import com.thompgt.regime.PriceSeries;
import com.thompgt.regime.WalkForward;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.Benchmark;
import org.openjdk.jmh.annotations.BenchmarkMode;
import org.openjdk.jmh.annotations.Fork;
import org.openjdk.jmh.annotations.Measurement;
import org.openjdk.jmh.annotations.Mode;
import org.openjdk.jmh.annotations.OutputTimeUnit;
import org.openjdk.jmh.annotations.Scope;
import org.openjdk.jmh.annotations.Setup;
import org.openjdk.jmh.annotations.State;
import org.openjdk.jmh.annotations.Warmup;

/** As many bars as the SPY run in docs/PRD-java.md, with generated prices. */
@State(Scope.Benchmark)
@BenchmarkMode(Mode.AverageTime)
@OutputTimeUnit(TimeUnit.MICROSECONDS)
@Warmup(iterations = 3, time = 1)
@Measurement(iterations = 5, time = 1)
@Fork(2)
public class BacktestBenchmark {
    private static final int BARS = 3373;

    private final Backtest backtest = new Backtest(EngineSettings.defaults());
    private final WalkForward walkForward = new WalkForward(EngineSettings.defaults());
    private PriceSeries prices;
    private double[] closes;

    @Setup
    public void createPrices() {
        Random random = new Random(20261230);
        List<Bar> bars = new ArrayList<>(BARS);
        closes = new double[BARS];
        double close = 100;
        for (int t = 0; t < BARS; t++) {
            close *= Math.exp(0.0004 + 0.01 * random.nextGaussian());
            closes[t] = close;
            double volume = 1e6 * (1 + random.nextDouble());
            bars.add(
                    new Bar(
                            LocalDate.EPOCH.plusDays(t),
                            close,
                            close * 1.005,
                            close * 0.995,
                            close,
                            volume));
        }
        prices = PriceSeries.of(bars);
    }

    @Benchmark
    public BacktestResult fullBacktest() {
        return backtest.run(prices);
    }

    @Benchmark
    public WalkForward.Result walkForward() {
        return walkForward.run(prices, LocalDate.EPOCH);
    }

    @Benchmark
    public double[] realizedVolatility() {
        return Indicators.realizedVolatility(closes, 20, 252);
    }
}
