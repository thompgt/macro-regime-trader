package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.Arrays;
import java.util.List;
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
}
