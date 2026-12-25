package com.thompgt.regime;

import java.time.LocalDate;
import java.util.Locale;
import java.util.Objects;
import java.util.Optional;
import java.util.regex.Pattern;

/**
 * What to backtest. The ticker is trimmed and upper-cased, so equal requests are equal records.
 *
 * @param end the day after the last bar wanted, or empty for everything up to the last finished
 *     session
 */
public record BacktestSpec(String ticker, LocalDate start, Optional<LocalDate> end) {

    // The same rule as the Python engine. It excludes path separators, because the ticker
    // becomes part of a file name.
    private static final Pattern TICKER = Pattern.compile("[A-Z0-9^][A-Z0-9.^=_-]*");

    public BacktestSpec {
        ticker = ticker.strip().toUpperCase(Locale.ROOT);
        Objects.requireNonNull(start, "start");
        Objects.requireNonNull(end, "end");
        if (!TICKER.matcher(ticker).matches()) {
            throw new IllegalArgumentException("Not a valid ticker: '" + ticker + "'");
        }
        if (end.isPresent() && !end.get().isAfter(start)) {
            throw new IllegalArgumentException(
                    "end " + end.get() + " must be after start " + start);
        }
    }
}
