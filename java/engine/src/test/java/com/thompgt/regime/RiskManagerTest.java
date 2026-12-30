package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;

import java.time.LocalDate;
import java.util.Optional;
import java.util.OptionalDouble;
import org.junit.jupiter.api.Test;

/** One test for each arrow in {@link RiskState}, and for each way of staying put. */
class RiskManagerTest {
    // Halt above a 4% loss for 3 bars, lock above a 50% fall.
    private static final EngineSettings.RiskLimits LIMITS =
            new EngineSettings.RiskLimits(0.04, 3, 0.5);
    private static final Signal WANTS_1_5 =
            new Signal(
                    LocalDate.EPOCH,
                    Optional.of(Regime.SUSTAINED_BULL),
                    1.5,
                    OptionalDouble.empty());

    private static RiskManager in(RiskState state) {
        return new RiskManager(LIMITS, state);
    }

    @Test
    void approvesTheSignalUnchangedAndRemembersThePeak() {
        RiskManager risk = new RiskManager(LIMITS);
        assertEquals(new RiskDecision.Approved(1.5), risk.decide(WANTS_1_5, 100, 110));
        assertEquals(new RiskState.Trading(110), risk.state());

        risk.decide(WANTS_1_5, 110, 108);
        assertEquals(new RiskState.Trading(110), risk.state());
    }

    @Test
    void aLossAtTheLimitIsStillAllowed() {
        assertInstanceOf(
                RiskDecision.Approved.class,
                in(new RiskState.Trading(100)).decide(WANTS_1_5, 100, 96));
    }

    @Test
    void aLargerLossHaltsTrading() {
        RiskManager risk = in(new RiskState.Trading(100));
        assertEquals(new RiskDecision.Halted(3), risk.decide(WANTS_1_5, 100, 95.9));
        assertEquals(new RiskState.Halted(100, 3), risk.state());
    }

    @Test
    void theHaltCountsDownAndThenTradingResumes() {
        RiskManager risk = in(new RiskState.Trading(100));
        risk.decide(WANTS_1_5, 100, 95);
        assertEquals(new RiskDecision.Halted(2), risk.decide(WANTS_1_5, 95, 95));
        assertEquals(new RiskDecision.Halted(1), risk.decide(WANTS_1_5, 95, 95));
        assertEquals(new RiskDecision.Halted(0), risk.decide(WANTS_1_5, 95, 95));
        assertEquals(new RiskState.Trading(100), risk.state());
        assertEquals(new RiskDecision.Approved(1.5), risk.decide(WANTS_1_5, 95, 95));
    }

    @Test
    void anotherLossDuringAHaltDoesNotRestartIt() {
        RiskManager risk = in(new RiskState.Halted(100, 2));
        assertEquals(new RiskDecision.Halted(1), risk.decide(WANTS_1_5, 95, 85));
    }

    @Test
    void aHighDuringAHaltRaisesThePeak() {
        RiskManager risk = in(new RiskState.Halted(100, 2));
        risk.decide(WANTS_1_5, 100, 120);
        assertEquals(new RiskState.Halted(120, 1), risk.state());
    }

    @Test
    void aFallAtTheLimitDoesNotLockButALargerOneDoes() {
        assertInstanceOf(
                RiskDecision.Approved.class,
                in(new RiskState.Trading(100)).decide(WANTS_1_5, 50, 50));

        RiskManager risk = in(new RiskState.Trading(100));
        assertEquals(new RiskDecision.Locked(0.6), risk.decide(WANTS_1_5, 41, 40));
        assertEquals(new RiskState.Locked(0.6), risk.state());
    }

    @Test
    void theLockTakesPriorityOverAHalt() {
        assertInstanceOf(
                RiskDecision.Locked.class,
                in(new RiskState.Trading(100)).decide(WANTS_1_5, 100, 40));
        assertInstanceOf(
                RiskDecision.Locked.class,
                in(new RiskState.Halted(100, 2)).decide(WANTS_1_5, 41, 40));
    }

    @Test
    void nothingLeadsOutOfALock() {
        RiskManager risk = in(new RiskState.Locked(0.6));
        assertEquals(new RiskDecision.Locked(0.6), risk.decide(WANTS_1_5, 500, 1000));
        assertEquals(new RiskState.Locked(0.6), risk.state());
    }

    @Test
    void aFallMayExceedTheWholeAccount() {
        RiskManager risk = in(new RiskState.Trading(100));
        assertEquals(new RiskDecision.Locked(1.2), risk.decide(WANTS_1_5, 100, -20));
    }
}
