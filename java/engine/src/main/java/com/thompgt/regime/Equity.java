package com.thompgt.regime;

import java.util.Arrays;

/** Arithmetic on equity curves. */
final class Equity {
    private Equity() {}

    /** Scales a curve so that it begins at {@code startingBalance}. */
    static double[] rebase(double[] equity, double startingBalance) {
        if (equity.length == 0 || equity[0] == 0) {
            return equity.clone();
        }
        return Arrays.stream(equity).map(e -> e / equity[0] * startingBalance).toArray();
    }
}
