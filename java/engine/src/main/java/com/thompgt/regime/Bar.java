package com.thompgt.regime;

import java.time.LocalDate;
import java.util.Objects;

/**
 * One day of prices.
 *
 * <p>An open or close outside the high-low range is allowed, as it is in the Python engine:
 * Yahoo publishes such bars for real currencies and foreign listings.
 */
public record Bar(
        LocalDate date, double open, double high, double low, double close, double volume) {

    public Bar {
        Objects.requireNonNull(date, "date");
        Require.positive(open, "open");
        Require.positive(high, "high");
        Require.positive(low, "low");
        Require.positive(close, "close");
        Require.notNegative(volume, "volume");
    }
}
