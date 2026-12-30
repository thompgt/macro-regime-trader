package com.thompgt.regime;

import java.util.Objects;

/**
 * The only way from a {@link Signal} to the broker. Call {@link #decide} once per bar, in order.
 */
public final class RiskManager {
    private final EngineSettings.RiskLimits limits;
    private RiskState state;

    public RiskManager(EngineSettings.RiskLimits limits) {
        this(limits, new RiskState.Trading(0));
    }

    /** Carries on from a saved state. */
    public RiskManager(EngineSettings.RiskLimits limits, RiskState state) {
        this.limits = Objects.requireNonNull(limits, "limits");
        this.state = Objects.requireNonNull(state, "state");
    }

    public RiskState state() {
        return state;
    }

    /**
     * @param dayStartEquity equity at the close before last. Passing {@code equity} for this as
     *     well would make every one-day loss zero, and the halt could never happen.
     * @param equity equity at the last close
     */
    public RiskDecision decide(Signal signal, double dayStartEquity, double equity) {
        return switch (state) {
            case RiskState.Locked(double drawdown) -> new RiskDecision.Locked(drawdown);
            case RiskState.Trading(double oldPeak) -> {
                double peak = Math.max(oldPeak, equity);
                yield mustLock(peak, equity)
                        ? lock(peak, equity)
                        : trade(signal, dayStartEquity, equity, peak);
            }
            case RiskState.Halted(double oldPeak, int remaining) -> {
                double peak = Math.max(oldPeak, equity);
                yield mustLock(peak, equity) ? lock(peak, equity) : sitOut(peak, remaining - 1);
            }
        };
    }

    private boolean mustLock(double peak, double equity) {
        return fall(peak, equity) > limits.lockDrawdown();
    }

    private RiskDecision lock(double peak, double equity) {
        double drawdown = fall(peak, equity);
        state = new RiskState.Locked(drawdown);
        return new RiskDecision.Locked(drawdown);
    }

    private RiskDecision trade(Signal signal, double dayStartEquity, double equity, double peak) {
        if (fall(dayStartEquity, equity) > limits.haltLoss()) {
            return sitOut(peak, limits.haltBars());
        }
        state = new RiskState.Trading(peak);
        return new RiskDecision.Approved(signal.targetExposure());
    }

    private RiskDecision sitOut(double peak, int remaining) {
        state = remaining > 0 ? new RiskState.Halted(peak, remaining) : new RiskState.Trading(peak);
        return new RiskDecision.Halted(remaining);
    }

    private static double fall(double from, double to) {
        return from <= 0 ? 0 : Math.max(0, (from - to) / from);
    }
}
