package com.thompgt.regime;

import java.time.LocalDate;
import java.util.Objects;
import java.util.Optional;
import java.util.OptionalDouble;

/**
 * What the strategy wants to hold, before the risk check.
 *
 * @param regime empty while there is too little history to tell, when nothing may be held
 * @param targetExposure fraction of equity to hold. Above 1 means borrowing; never negative,
 *     because the strategy does not short.
 */
public record Signal(
        LocalDate date, Optional<Regime> regime, double targetExposure, OptionalDouble stopPrice) {

    public Signal {
        Objects.requireNonNull(date, "date");
        Objects.requireNonNull(regime, "regime");
        Require.notNegative(targetExposure, "targetExposure");
        Require.that(
                regime.isPresent() || targetExposure == 0,
                "A bar without a regime cannot have a position");
        // An ATR stop is close minus a multiple of the range, so it can fall below zero.
        stopPrice.ifPresent(stop -> Require.finite(stop, "stopPrice"));
    }
}
