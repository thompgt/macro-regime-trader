package com.thompgt.regime;

/** The risk check's answer to a {@link Signal}. Only {@link Approved} may hold a position. */
public sealed interface RiskDecision {

    /** The exposure the broker may move to. */
    default double exposure() {
        return switch (this) {
            case Approved(double target) -> target;
            case Halted _, Locked _ -> 0.0;
        };
    }

    record Approved(double exposure) implements RiskDecision {
        public Approved {
            Require.notNegative(exposure, "exposure");
        }
    }

    /** Out of the market for a while after a large one-day loss. */
    record Halted(int barsRemaining) implements RiskDecision {
        public Halted {
            Require.notNegative(barsRemaining, "barsRemaining");
        }
    }

    /**
     * Out of the market for good after an extreme fall from the peak.
     *
     * @param drawdown the fall that caused the lock, as a positive fraction. It can exceed 1,
     *     since a borrowed position can lose more than the account holds.
     */
    record Locked(double drawdown) implements RiskDecision {
        public Locked {
            Require.positive(drawdown, "drawdown");
        }
    }
}
