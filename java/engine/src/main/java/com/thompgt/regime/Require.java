package com.thompgt.regime;

/** Checks shared by the constructors. Each throws {@link IllegalArgumentException}. */
final class Require {
    private Require() {}

    static void that(boolean valid, String message) {
        if (!valid) {
            throw new IllegalArgumentException(message);
        }
    }

    static void finite(double value, String name) {
        check(Double.isFinite(value), value, name, "finite");
    }

    static void positive(double value, String name) {
        check(Double.isFinite(value) && value > 0, value, name, "positive and finite");
    }

    static void notNegative(double value, String name) {
        check(Double.isFinite(value) && value >= 0, value, name, "zero or more, and finite");
    }

    static void atLeast(int value, int minimum, String name) {
        check(value >= minimum, value, name, "at least " + minimum);
    }

    /** Above 0, up to and including 1. */
    static void fraction(double value, String name) {
        check(value > 0 && value <= 1, value, name, "above 0 and at most 1");
    }

    /** From 0 to 1, both included. */
    static void between0And1(double value, String name) {
        check(value >= 0 && value <= 1, value, name, "from 0 to 1");
    }

    private static void check(boolean valid, Number value, String name, String rule) {
        if (!valid) {
            throw new IllegalArgumentException(name + " must be " + rule + ", but was " + value);
        }
    }
}
