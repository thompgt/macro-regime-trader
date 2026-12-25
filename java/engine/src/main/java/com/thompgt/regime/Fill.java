package com.thompgt.regime;

import java.time.LocalDate;
import java.util.Objects;

/** What the broker did on one bar. */
public sealed interface Fill {

    LocalDate date();

    /** The price traded at, after slippage. For {@link Held}, the closing price. */
    double price();

    /** Interest for the bar: positive when idle cash earned it, negative when borrowing cost it. */
    double financing();

    record Bought(
            LocalDate date, double quantity, double price, double slippageCost, double financing)
            implements Fill {
        public Bought {
            checkTrade(date, quantity, price, slippageCost, financing);
        }
    }

    record Sold(
            LocalDate date,
            double quantity,
            double price,
            double slippageCost,
            double financing,
            SellReason reason)
            implements Fill {
        public Sold {
            checkTrade(date, quantity, price, slippageCost, financing);
            Objects.requireNonNull(reason, "reason");
        }
    }

    record Held(LocalDate date, double price, double financing) implements Fill {
        public Held {
            checkBar(date, price, financing);
        }
    }

    /** A stop-loss also starts a waiting period before buying again. */
    enum SellReason {
        REBALANCE,
        STOP_LOSS
    }

    private static void checkTrade(
            LocalDate date, double quantity, double price, double slippageCost, double financing) {
        checkBar(date, price, financing);
        Require.positive(quantity, "quantity");
        Require.notNegative(slippageCost, "slippageCost");
    }

    private static void checkBar(LocalDate date, double price, double financing) {
        Objects.requireNonNull(date, "date");
        Require.positive(price, "price");
        Require.finite(financing, "financing");
    }
}
