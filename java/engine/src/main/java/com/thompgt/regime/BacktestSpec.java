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
 * @param holdoutReason why a {@link Holdout} ticker may be looked at. Without one, such a request
 *     cannot be created. For any other ticker it is ignored and dropped.
 */
public record BacktestSpec(
        String ticker, LocalDate start, Optional<LocalDate> end, Optional<String> holdoutReason) {

    // The same rule as the Python engine. It excludes path separators, because the ticker
    // becomes part of a file name.
    private static final Pattern TICKER = Pattern.compile("[A-Z0-9^][A-Z0-9.^=_-]*");

    public BacktestSpec {
        ticker = ticker.strip().toUpperCase(Locale.ROOT);
        Objects.requireNonNull(start, "start");
        Objects.requireNonNull(end, "end");
        Require.that(TICKER.matcher(ticker).matches(), "Not a valid ticker: '" + ticker + "'");
        Require.that(
                end.isEmpty() || end.get().isAfter(start),
                "end " + end.orElse(null) + " must be after start " + start);

        holdoutReason = holdoutReason.map(String::strip).filter(reason -> !reason.isEmpty());
        if (Holdout.TICKERS.contains(ticker)) {
            Require.that(
                    holdoutReason.isPresent(),
                    ticker
                            + " is in the locked holdout. Once you have looked at it, it can no"
                            + " longer test a strategy fairly. Give a reason to open it.");
        } else {
            holdoutReason = Optional.empty();
        }
    }

    public BacktestSpec(String ticker, LocalDate start, Optional<LocalDate> end) {
        this(ticker, start, end, Optional.empty());
    }
}
