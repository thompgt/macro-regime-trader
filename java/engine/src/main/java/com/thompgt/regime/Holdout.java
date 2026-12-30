package com.thompgt.regime;

import java.util.Set;

/**
 * Tickers that no setting has been chosen on, kept unseen so that a finished strategy has somewhere
 * fair to be tested. {@link BacktestSpec} refuses them unless a reason is given.
 */
public final class Holdout {
    /** The same list as the Python engine, which a test checks. */
    public static final Set<String> TICKERS = Set.of("EWJ", "EWC", "EWZ", "EWH", "MDY");

    private Holdout() {}
}
