package com.thompgt.regime;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.function.IntToDoubleFunction;

/** Simple price paths for tests. */
final class Paths {
    private Paths() {}

    /** Builds a path from its daily log returns, starting at 100. */
    static PriceSeries of(int size, IntToDoubleFunction dailyReturn) {
        List<Bar> bars = new ArrayList<>();
        double close = 100;
        for (int t = 0; t < size; t++) {
            close *= Math.exp(dailyReturn.applyAsDouble(t));
            bars.add(new Bar(day(t), close, close, close, close, 1000));
        }
        return PriceSeries.of(bars);
    }

    /** Rises steadily, with a little noise so that volatility can be ranked. */
    static PriceSeries rising(int size) {
        return of(size, t -> 0.002 + 0.002 * Math.sin(t));
    }

    static LocalDate day(int t) {
        return LocalDate.EPOCH.plusDays(t);
    }
}
