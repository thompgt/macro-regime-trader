package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;

/** Small cases worked out by hand. {@link PythonParityTest} covers realistic ones. */
class IndicatorsTest {
    private static final double NONE = Double.NaN;

    @Test
    void rollingMeanStartsAtTheMinimumAndThenSlides() {
        assertArrayEquals(
                new double[] {NONE, 1.5, 2, 3},
                Indicators.rollingMean(new double[] {1, 2, 3, 4}, 3, 2));
    }

    @Test
    void rollingMeanOfEqualValuesIsExactlyThatValue() {
        double[] flat = {0.1, 0.1, 0.1, 0.1, 0.1, 0.1};
        // Adding six of these and dividing gives 0.09999999999999999.
        assertEquals(0.1, Indicators.rollingMean(flat, 6, 6)[5]);
    }

    @Test
    void exponentialMeanWeighsRecentValuesMore() {
        // With a span of 3, each new value counts for half.
        assertArrayEquals(
                new double[] {NONE, 3, 5},
                Indicators.exponentialMean(new double[] {2, 4, 7}, 3, 2));
    }

    @Test
    void exponentialMeanAgesAcrossAGap() {
        double[] result = Indicators.exponentialMean(new double[] {NONE, 2, NONE, 8}, 3, 1);
        // Two steps have halved the old weight twice: (0.25 * 2 + 0.5 * 8) / 0.75.
        assertArrayEquals(new double[] {NONE, 2, 2, 6}, result, 1e-12);
    }

    @Test
    void volatilityNeedsAFullWindowOfReturns() {
        double[] result = Indicators.realizedVolatility(new double[] {1, Math.E, 1, 1}, 2, 4);
        // Log returns are 1, -1 and 0. The yearly factor is the square root of 4.
        assertArrayEquals(new double[] {NONE, NONE, 2, 1}, result, 1e-12);
    }

    @Test
    void volatilityOfAnUnmovedPriceIsZero() {
        assertEquals(0, Indicators.realizedVolatility(new double[] {5, 5, 5}, 2, 252)[2]);
    }

    @Test
    void rankSharesTiesAndSkipsMissingValues() {
        // The fourth value ties for first and second of three, so its rank is 1.5 / 3.
        assertArrayEquals(
                new double[] {NONE, NONE, 1, 0.5, 0.75},
                Indicators.rollingRank(new double[] {NONE, 1, 3, 1, 2}, 5, 2));
    }

    @Test
    void zScoreIsMissingWhenAllValuesAreEqual() {
        assertArrayEquals(
                new double[] {NONE, NONE, 1},
                Indicators.rollingZScore(new double[] {4, 4, 6}, 2));
    }

    @Test
    void trueRangeReachesToThePreviousClose() {
        double[] result =
                Indicators.averageTrueRange(
                        new double[] {11, 20, 9}, new double[] {10, 19, 8}, new double[] {10, 19, 9}, 1);
        // The second day jumps up by 10, and the third falls by 11.
        assertArrayEquals(new double[] {1, 10, 11}, result);
    }

    @Test
    void shortOrEmptyInputGivesNoValues() {
        assertEquals(0, Indicators.rollingMean(new double[0], 3, 3).length);
        assertArrayEquals(
                new double[] {NONE, NONE}, Indicators.rollingMean(new double[] {1, 2}, 3, 3));
        assertArrayEquals(
                new double[] {NONE}, Indicators.realizedVolatility(new double[] {1}, 2, 252));
    }

    @Test
    void refusesUnusableWindows() {
        double[] values = {1, 2, 3};
        assertThrows(
                IllegalArgumentException.class, () -> Indicators.rollingMean(values, 2, 3));
        assertThrows(
                IllegalArgumentException.class, () -> Indicators.rollingMean(values, 2, 0));
        assertThrows(
                IllegalArgumentException.class, () -> Indicators.exponentialMean(values, 0, 1));
        assertThrows(
                IllegalArgumentException.class,
                () -> Indicators.realizedVolatility(values, 1, 252));
        assertThrows(
                IllegalArgumentException.class, () -> Indicators.realizedVolatility(values, 2, 0));
    }
}
