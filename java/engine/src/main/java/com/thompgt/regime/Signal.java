package com.thompgt.regime;

import java.time.LocalDate;
import java.util.Objects;
import java.util.OptionalDouble;

/**
 * What the strategy wants to hold, before the risk check.
 *
 * @param targetExposure fraction of equity to hold. Above 1 means borrowing; never negative,
 *     because the strategy does not short.
 */
public record Signal(
        LocalDate date,
        Regime regime,
        double targetExposure,
        OptionalDouble stopPrice,
        String reason) {

    public Signal {
        Objects.requireNonNull(date, "date");
        Objects.requireNonNull(regime, "regime");
        Objects.requireNonNull(stopPrice, "stopPrice");
        Objects.requireNonNull(reason, "reason");
        Require.notNegative(targetExposure, "targetExposure");
        // An ATR stop is close minus a multiple of the range, so it can fall below zero.
        stopPrice.ifPresent(stop -> Require.finite(stop, "stopPrice"));
    }
}
