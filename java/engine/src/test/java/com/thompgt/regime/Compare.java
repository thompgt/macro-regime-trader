package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertEquals;

/** The tolerances of docs/PRD-java.md section 6. */
final class Compare {
    private static final double TOLERANCE = 1e-9;

    private Compare() {}

    /** Missing values must match exactly, and so must zeros, since the tolerance is relative. */
    static void column(double[] expected, double[] actual, String name) {
        assertEquals(expected.length, actual.length, name + ": length");
        for (int t = 0; t < expected.length; t++) {
            relative(expected[t], actual[t], name + ", bar " + t);
        }
    }

    static void relative(double expected, double actual, String where) {
        double tolerance = Double.isNaN(expected) ? 0 : Math.abs(expected) * TOLERANCE;
        assertEquals(expected, actual, tolerance, where);
    }

    static void absolute(double expected, double actual, String where) {
        assertEquals(expected, actual, TOLERANCE, where);
    }
}
