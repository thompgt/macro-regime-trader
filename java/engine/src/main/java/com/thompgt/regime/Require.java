package com.thompgt.regime;

/** Checks shared by the record constructors. Each returns the value it accepted. */
final class Require {
    private Require() {}

    static double finite(double value, String name) {
        return check(Double.isFinite(value), value, name, "finite");
    }

    static double positive(double value, String name) {
        return check(Double.isFinite(value) && value > 0, value, name, "positive and finite");
    }

    static double notNegative(double value, String name) {
        return check(Double.isFinite(value) && value >= 0, value, name, "zero or more, and finite");
    }

    private static double check(boolean valid, double value, String name, String rule) {
        if (!valid) {
            throw new IllegalArgumentException(name + " must be " + rule + ", but was " + value);
        }
        return value;
    }
}
