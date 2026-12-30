package com.thompgt.regime;

/**
 * What the risk check remembers between bars. It is a value, so it can be saved and restored, and
 * a restart need not forget that trading was stopped.
 *
 * <pre>
 *   Trading --one-day loss above the limit--&gt; Halted --countdown over--&gt; Trading
 *   Trading or Halted --fall from the peak above the limit--&gt; Locked, for good
 * </pre>
 */
public sealed interface RiskState {

    /** @param peak highest equity seen, or 0 before the first bar */
    record Trading(double peak) implements RiskState {
        public Trading {
            Require.notNegative(peak, "peak");
        }
    }

    /** @param barsRemaining bars still to sit out after the current one */
    record Halted(double peak, int barsRemaining) implements RiskState {
        public Halted {
            Require.notNegative(peak, "peak");
            Require.atLeast(barsRemaining, 1, "barsRemaining");
        }
    }

    /** @param drawdown the fall that caused the lock, as a positive fraction */
    record Locked(double drawdown) implements RiskState {
        public Locked {
            Require.positive(drawdown, "drawdown");
        }
    }
}
