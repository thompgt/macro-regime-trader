package com.thompgt.regime;

import java.time.LocalDate;
import java.util.Objects;
import java.util.OptionalDouble;

/**
 * A simulated account holding cash and one asset. It buys and sells at the close, loses slippage on
 * every trade, earns interest on idle cash and pays it on borrowed cash.
 *
 * <p>A fall that takes all the equity closes the account: it sells everything, then neither trades
 * nor pays interest again.
 */
public final class Broker {
    // Fewer shares than this are not worth an order.
    private static final double SMALLEST_TRADE = 1e-9;

    private final EngineSettings.Account account;
    private double cash;
    private double shares;
    private OptionalDouble stop = OptionalDouble.empty();

    public Broker(EngineSettings.Account account) {
        this.account = Objects.requireNonNull(account, "account");
        this.cash = account.startingBalance();
    }

    public double cash() {
        return cash;
    }

    public double shares() {
        return shares;
    }

    public OptionalDouble stop() {
        return stop;
    }

    public double equity(double price) {
        return cash + shares * price;
    }

    /** Fraction of equity held in the asset; above 1 when borrowing. */
    public double exposure(double price) {
        double equity = equity(price);
        return equity == 0 ? 0 : shares * price / equity;
    }

    /**
     * Moves the account on by one bar.
     *
     * @param target exposure to move to, unless the stop sells first
     * @param newStop raises the trailing stop; it never comes down while a position is held
     * @param cashRate yearly rate that idle cash earned
     */
    public Fill step(
            LocalDate date, double price, double target, OptionalDouble newStop, double cashRate) {
        Require.positive(price, "price");
        Require.notNegative(target, "target");
        double financing = accrueInterest(cashRate);

        if (stop.isPresent() && shares > 0 && price <= stop.getAsDouble()) {
            stop = OptionalDouble.empty();
            return sell(date, shares, price, financing, Fill.SellReason.STOP_LOSS);
        }
        Fill fill = rebalance(date, price, target, financing);
        if (shares == 0) {
            // The next position must not inherit a stop that may be above its own price.
            stop = OptionalDouble.empty();
        } else if (newStop.isPresent()) {
            stop = OptionalDouble.of(Math.max(newStop.getAsDouble(), stop.orElse(newStop.getAsDouble())));
        }
        return fill;
    }

    private double accrueInterest(double cashRate) {
        boolean wipedOut = shares == 0 && cash < 0;
        if (wipedOut) {
            // Returns are ratios of equity, so a growing debt would be reported as a gain.
            return 0;
        }
        // Borrowing costs a fixed margin above what cash earns.
        double margin = account.marginRate() - account.cashRate();
        double rate = cash < 0 ? cashRate + margin : cashRate;
        double interest = cash * rate / account.tradingDaysPerYear();
        cash += interest;
        return interest;
    }

    private Fill rebalance(LocalDate date, double price, double wanted, double financing) {
        double equity = equity(price);
        // A multiple of negative equity would be a short position.
        double target = equity > 0 ? wanted : 0;
        double change = target * equity - shares * price;
        // Prices move exposure off its target every day. Correcting that daily would only pay
        // slippage, so small drifts are left alone. Selling everything is never put off.
        boolean withinBand =
                target > 0 && Math.abs(change) / equity < account.rebalanceBand();
        if (withinBand || Math.abs(change) / price < SMALLEST_TRADE) {
            return new Fill.Held(date, price, financing);
        }
        if (change > 0) {
            return buy(date, change, price, financing);
        }
        // Working out the quantity of a full exit from its value would leave a speck behind.
        double quantity = target == 0 ? shares : -change / price;
        return sell(date, quantity, price, financing, Fill.SellReason.REBALANCE);
    }

    private Fill buy(LocalDate date, double amount, double price, double financing) {
        double fillPrice = price * (1 + account.slippage());
        double quantity = amount / fillPrice;
        cash -= quantity * fillPrice;
        shares += quantity;
        return new Fill.Bought(
                date, quantity, fillPrice, quantity * price * account.slippage(), financing);
    }

    private Fill sell(
            LocalDate date,
            double quantity,
            double price,
            double financing,
            Fill.SellReason reason) {
        double fillPrice = price * (1 - account.slippage());
        cash += quantity * fillPrice;
        shares -= quantity;
        return new Fill.Sold(
                date, quantity, fillPrice, quantity * price * account.slippage(), financing, reason);
    }
}
