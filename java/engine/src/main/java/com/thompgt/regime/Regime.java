package com.thompgt.regime;

import java.util.Arrays;

/** What kind of market a bar belongs to. */
public enum Regime {
    SUSTAINED_BULL("sustained_bull"),
    VOLATILE_DISTRIBUTION("volatile_distribution"),
    STRUCTURAL_BEAR("structural_bear"),
    COMPRESSED_LIQUIDITY("compressed_liquidity");

    private final String label;

    Regime(String label) {
        this.label = label;
    }

    /** The name used by the Python engine and the JSON API. */
    public String label() {
        return label;
    }

    public static Regime fromLabel(String label) {
        return Arrays.stream(values())
                .filter(regime -> regime.label.equals(label))
                .findFirst()
                .orElseThrow(() -> new IllegalArgumentException("Unknown regime: " + label));
    }
}
