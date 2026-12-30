package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.LocalDate;
import java.util.OptionalDouble;
import org.junit.jupiter.api.Test;

class BrokerTest {
    private static final LocalDate DAY = LocalDate.EPOCH;
    private static final OptionalDouble NO_STOP = OptionalDouble.empty();
    private static final double CLOSE_ENOUGH = 1e-9;

    /** 1000 in cash and a band of 0.25; other costs as given. */
    private static Broker broker(double slippage, double marginRate, double cashRate) {
        return new Broker(
                new EngineSettings.Account(1000, slippage, marginRate, cashRate, 250, 0.25));
    }

    private static Broker free() {
        return broker(0, 0, 0);
    }

    @Test
    void startsFlat() {
        Broker broker = free();
        assertEquals(1000, broker.cash());
        assertEquals(0, broker.shares());
        assertEquals(0, broker.exposure(10));
    }

    @Test
    void buysToTheTarget() {
        Broker broker = free();
        Fill fill = broker.step(DAY, 10, 0.5, NO_STOP, 0);
        assertEquals(new Fill.Bought(DAY, 50, 10, 0, 0), fill);
        assertEquals(500, broker.cash());
        assertEquals(0.5, broker.exposure(10));
    }

    @Test
    void borrowsAboveFullExposure() {
        Broker broker = free();
        broker.step(DAY, 10, 1.5, NO_STOP, 0);
        assertEquals(-500, broker.cash());
        assertEquals(1000, broker.equity(10));
    }

    @Test
    void slippageWorksAgainstBothSides() {
        Broker broker = broker(0.01, 0, 0);
        Fill bought = broker.step(DAY, 10, 1, NO_STOP, 0);
        assertEquals(10.1, bought.price(), CLOSE_ENOUGH);
        assertEquals(0, broker.cash(), CLOSE_ENOUGH);

        Fill sold = broker.step(DAY, 10, 0, NO_STOP, 0);
        assertEquals(9.9, sold.price(), CLOSE_ENOUGH);
        assertEquals(1000 / 10.1 * 9.9, broker.equity(10), CLOSE_ENOUGH);
    }

    @Test
    void leavesSmallDriftsAlone() {
        Broker broker = free();
        broker.step(DAY, 10, 0.5, NO_STOP, 0);
        assertInstanceOf(Fill.Held.class, broker.step(DAY, 11, 0.7, NO_STOP, 0));
        assertInstanceOf(Fill.Bought.class, broker.step(DAY, 11, 0.8, NO_STOP, 0));
    }

    @Test
    void sellsEverythingEvenInsideTheBand() {
        Broker broker = free();
        broker.step(DAY, 10, 0.5, NO_STOP, 0);
        broker.step(DAY, 1, 0.09, NO_STOP, 0); // the position is now a tenth of equity
        Fill fill = broker.step(DAY, 1, 0, NO_STOP, 0);
        assertEquals(Fill.SellReason.REBALANCE, ((Fill.Sold) fill).reason());
        assertEquals(0, broker.shares());
    }

    @Test
    void paysInterestOnCashAndChargesMoreForBorrowing() {
        Broker idle = broker(0, 0.05, 0.02);
        assertEquals(1000 * 0.02 / 250, idle.step(DAY, 10, 0, NO_STOP, 0.02).financing());
        assertEquals(1000 * (1 + 0.02 / 250), idle.cash(), CLOSE_ENOUGH);

        Broker borrower = broker(0, 0.05, 0.02);
        borrower.step(DAY, 10, 1.5, NO_STOP, 0);
        // The three-point margin moves with the rate cash earns.
        assertEquals(
                -500 * 0.07 / 250,
                borrower.step(DAY, 10, 1.5, NO_STOP, 0.04).financing(),
                CLOSE_ENOUGH);
    }

    @Test
    void theStopSellsEverythingAndIsThenGone() {
        Broker broker = free();
        broker.step(DAY, 10, 1, OptionalDouble.of(9), 0);
        Fill fill = broker.step(DAY, 9, 1, OptionalDouble.of(8), 0);
        assertEquals(new Fill.Sold(DAY, 100, 9, 0, 0, Fill.SellReason.STOP_LOSS), fill);
        assertEquals(0, broker.shares());
        assertTrue(broker.stop().isEmpty());
    }

    @Test
    void theStopOnlyRises() {
        Broker broker = free();
        broker.step(DAY, 10, 1, OptionalDouble.of(8), 0);
        broker.step(DAY, 11, 1, OptionalDouble.of(9), 0);
        broker.step(DAY, 11, 1, OptionalDouble.of(7), 0);
        broker.step(DAY, 11, 1, NO_STOP, 0);
        assertEquals(OptionalDouble.of(9), broker.stop());
    }

    @Test
    void aStopNeedsAPosition() {
        Broker broker = free();
        broker.step(DAY, 10, 0, OptionalDouble.of(9), 0);
        assertTrue(broker.stop().isEmpty());
    }

    @Test
    void aWipedOutAccountSellsEverythingAndStaysClosed() {
        Broker broker = broker(0, 0.05, 0.02);
        broker.step(DAY, 100, 1.5, NO_STOP, 0);
        // Falling 70% loses 105% of the account, so some of the loan is never repaid.
        assertInstanceOf(Fill.Sold.class, broker.step(DAY, 30, 1.5, NO_STOP, 0));
        assertEquals(0, broker.shares());
        double debt = broker.cash();
        assertTrue(debt < 0);

        for (double price : new double[] {60, 200}) {
            Fill fill = broker.step(DAY, price, 1.5, OptionalDouble.of(20), 0.05);
            assertEquals(new Fill.Held(DAY, price, 0), fill);
            assertEquals(debt, broker.equity(price));
            assertTrue(broker.stop().isEmpty());
        }
    }

    @Test
    void aStopDoesNotOutliveItsPosition() {
        Broker broker = free();
        broker.step(DAY, 100, 1, OptionalDouble.of(95), 0);
        broker.step(DAY, 97, 0, NO_STOP, 0);
        assertTrue(broker.stop().isEmpty());

        broker.step(DAY, 80, 1, OptionalDouble.of(75), 0);
        assertEquals(OptionalDouble.of(75), broker.stop());
        assertInstanceOf(Fill.Held.class, broker.step(DAY, 81, 1, OptionalDouble.of(76), 0));
    }

    @Test
    void refusesImpossibleOrders() {
        assertThrows(
                IllegalArgumentException.class, () -> free().step(DAY, 0, 1, NO_STOP, 0));
        assertThrows(
                IllegalArgumentException.class, () -> free().step(DAY, 10, -1, NO_STOP, 0));
    }
}
