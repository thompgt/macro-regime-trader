package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.stream.IntStream;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;

/** Every stage must give what the Python engine gave for the same bars and settings. */
class PythonParityTest {
    static List<Reference> scenarios() {
        return Reference.all();
    }

    @ParameterizedTest
    @MethodSource("scenarios")
    void features(Reference python) {
        EngineSettings settings = python.settings();
        RegimeFeatures features =
                RegimeFeatures.of(
                        python.prices(),
                        settings.regimeRules(),
                        settings.account().tradingDaysPerYear());

        Compare.column(python.stages().numbers("ema_fast"), features.fastMean(), "fast mean");
        Compare.column(python.stages().numbers("ema_slow"), features.slowMean(), "slow mean");
        Compare.column(python.stages().numbers("trend_ma"), features.trendMean(), "trend mean");
        Compare.column(
                python.stages().numbers("reclaim_ma"), features.reclaimMean(), "reclaim mean");
        Compare.column(python.stages().numbers("realized_vol"), features.volatility(), "volatility");
        Compare.column(
                python.stages().numbers("vol_rank"), features.volatilityRank(), "volatility rank");
        Compare.column(volumeScore(python), features.volumeZScore(), "volume score");
    }

    /**
     * Python's column, corrected where volume has not changed all window. There the score is
     * undefined, but rounding error left over from earlier bars makes pandas report a small
     * deviation and so a score of 0. Neither counts as expanding volume.
     */
    private static double[] volumeScore(Reference python) {
        double[] score = python.stages().numbers("volume_zscore");
        double[] volume = python.stages().numbers("volume");
        int window = python.settings().regimeRules().volumeWindow();
        for (int t = window - 1; t < score.length; t++) {
            boolean unchanged =
                    Arrays.stream(volume, t - window + 1, t + 1).distinct().count() == 1;
            if (unchanged && score[t] == 0) {
                score[t] = Double.NaN;
            }
        }
        return score;
    }

    @ParameterizedTest
    @MethodSource("scenarios")
    void regimes(Reference python) {
        assertEquals(
                python.regimes(),
                new RegimeClassifier(python.settings()).classify(python.prices()));
    }

    @ParameterizedTest
    @MethodSource("scenarios")
    void signals(Reference python) {
        PositionSizer sizer = new PositionSizer(python.settings());
        List<Signal> signals = sizer.signals(python.prices(), python.regimes());

        Compare.column(
                python.stages().numbers("vol_scalar"),
                sizer.volatilityScale(python.prices()),
                "volatility scale");
        Compare.column(
                python.stages().numbers("atr"), sizer.trueRange(python.prices()), "true range");
        Compare.column(
                python.stages().numbers("signal_exposure"),
                signals.stream().mapToDouble(Signal::targetExposure).toArray(),
                "target exposure");
        Compare.column(
                python.stages().numbers("signal_stop"),
                signals.stream().mapToDouble(s -> s.stopPrice().orElse(Double.NaN)).toArray(),
                "stop price");
    }

    @ParameterizedTest
    @MethodSource("scenarios")
    void everyFillAndTheAccount(Reference python) {
        BacktestResult result = new Backtest(python.settings()).run(python.prices());
        Reference.Table stages = python.stages();
        List<Fill> fills = result.fills();

        assertEquals(stages.text("side"), fills.stream().map(PythonParityTest::side).toList());
        Compare.column(
                stages.numbers("quantity"),
                fills.stream().mapToDouble(PythonParityTest::quantity).toArray(),
                "quantity");
        Compare.column(
                stages.numbers("price"), fills.stream().mapToDouble(Fill::price).toArray(), "price");
        Compare.column(
                stages.numbers("slippage_cost"),
                fills.stream().mapToDouble(PythonParityTest::slippage).toArray(),
                "slippage");
        Compare.column(
                stages.numbers("financing"),
                fills.stream().mapToDouble(Fill::financing).toArray(),
                "financing");
        Compare.column(stages.numbers("equity"), result.equity(), "equity");
        // Absolute, because Python leaves about 1e-16 behind after selling everything.
        double[] exposure = stages.numbers("exposure");
        for (int t = 0; t < exposure.length; t++) {
            Compare.absolute(exposure[t], result.exposure()[t], "exposure, bar " + t);
        }
    }

    @ParameterizedTest
    @MethodSource("scenarios")
    void fullSampleReport(Reference python) {
        PriceSeries prices = python.prices();
        int from = prices.indexOf(python.evaluationStart());
        double[] strategy =
                new Backtest(python.settings()).runFrom(prices, python.evaluationStart()).equity();
        checkReport(python, "full", from, strategy);
    }

    @ParameterizedTest
    @MethodSource("scenarios")
    void walkForwardReport(Reference python) {
        WalkForward.Result result =
                new WalkForward(python.settings()).run(python.prices(), python.evaluationStart());
        checkReport(python, "walk", result.firstBar(), result.equity());
    }

    /** Compares the strategy and both benchmarks: each curve, then its metrics. */
    private static void checkReport(Reference python, String mode, int from, double[] strategy) {
        int length = strategy.length;
        PriceSeries prices = python.prices();
        EngineSettings settings = python.settings();
        Map<String, double[]> curves =
                Map.of(
                        "strategy", strategy,
                        "buy_and_hold",
                                Benchmark.BUY_AND_HOLD.equity(prices, settings, from, length),
                        "dma_crossover",
                                Benchmark.MOVING_AVERAGE.equity(prices, settings, from, length));
        double[] cashRates = Metrics.cashRates(prices, settings, from, length);

        curves.forEach(
                (model, curve) -> {
                    String name = mode + " " + model;
                    // Python leaves the bars it does not report empty.
                    double[] padded = new double[prices.size()];
                    Arrays.fill(padded, Double.NaN);
                    System.arraycopy(curve, 0, padded, from, length);
                    Compare.column(python.stages().numbers(mode + "_" + model), padded, name);

                    int row = metricsRow(python.metrics(), mode, model);
                    Metrics actual =
                            Metrics.of(curve, cashRates, settings.account().tradingDaysPerYear());
                    checkMetric(python, "total_return", row, actual.totalReturn(), name);
                    checkMetric(python, "sharpe_ratio", row, actual.sharpe(), name);
                    checkMetric(python, "max_drawdown", row, actual.maxDrawdown(), name);
                    checkMetric(python, "win_rate", row, actual.winRate(), name);
                });
    }

    private static void checkMetric(
            Reference python, String metric, int row, double actual, String name) {
        Compare.absolute(python.metrics().numbers(metric)[row], actual, name + " " + metric);
    }

    private static int metricsRow(Reference.Table metrics, String mode, String model) {
        return IntStream.range(0, metrics.rows())
                .filter(i -> metrics.text("mode").get(i).equals(mode))
                .filter(i -> metrics.text("model").get(i).equals(model))
                .findFirst()
                .orElseThrow();
    }

    private static String side(Fill fill) {
        return switch (fill) {
            case Fill.Bought _ -> "buy";
            case Fill.Held _ -> "hold";
            case Fill.Sold sold ->
                    switch (sold.reason()) {
                        case REBALANCE -> "sell";
                        case STOP_LOSS -> "stop_loss";
                    };
        };
    }

    private static double quantity(Fill fill) {
        return switch (fill) {
            case Fill.Bought bought -> bought.quantity();
            case Fill.Sold sold -> sold.quantity();
            case Fill.Held _ -> 0;
        };
    }

    private static double slippage(Fill fill) {
        return switch (fill) {
            case Fill.Bought bought -> bought.slippageCost();
            case Fill.Sold sold -> sold.slippageCost();
            case Fill.Held _ -> 0;
        };
    }
}
