package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.time.LocalDate;
import java.util.Optional;
import java.util.OptionalDouble;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.junit.jupiter.params.provider.ValueSource;

class DomainTypesTest {
    private static final LocalDate DAY = LocalDate.of(2026, 1, 5);

    @ParameterizedTest
    @EnumSource
    void regimeLabelsRoundTrip(Regime regime) {
        assertEquals(regime, Regime.fromLabel(regime.label()));
    }

    @Test
    void unknownRegimeLabelIsRefused() {
        assertThrows(IllegalArgumentException.class, () -> Regime.fromLabel("sideways"));
    }

    @ParameterizedTest
    @ValueSource(doubles = {0, -1, Double.NaN, Double.POSITIVE_INFINITY})
    void barRefusesImpossiblePrices(double bad) {
        assertThrows(IllegalArgumentException.class, () -> new Bar(DAY, bad, 2, 1, 1.5, 0));
        assertThrows(IllegalArgumentException.class, () -> new Bar(DAY, 1.5, bad, 1, 1.5, 0));
        assertThrows(IllegalArgumentException.class, () -> new Bar(DAY, 1.5, 2, bad, 1.5, 0));
        assertThrows(IllegalArgumentException.class, () -> new Bar(DAY, 1.5, 2, 1, bad, 0));
    }

    @Test
    void barAllowsNoVolumeButNotNegativeVolume() {
        assertDoesNotThrow(() -> new Bar(DAY, 1.5, 2, 1, 1.5, 0));
        assertThrows(IllegalArgumentException.class, () -> new Bar(DAY, 1.5, 2, 1, 1.5, -1));
    }

    @Test
    void barAllowsACloseOutsideItsRangeLikePython() {
        assertDoesNotThrow(() -> new Bar(DAY, 1.5, 2, 1, 2.1, 0));
    }

    @Test
    void signalMayBorrowButNotShort() {
        assertDoesNotThrow(() -> signal(1.5, OptionalDouble.empty()));
        assertThrows(
                IllegalArgumentException.class, () -> signal(-0.1, OptionalDouble.empty()));
        assertThrows(
                IllegalArgumentException.class, () -> signal(1, OptionalDouble.of(Double.NaN)));
    }

    @Test
    void signalWithoutARegimeMustBeFlat() {
        assertDoesNotThrow(() -> new Signal(DAY, Optional.empty(), 0, OptionalDouble.empty()));
        assertThrows(
                IllegalArgumentException.class,
                () -> new Signal(DAY, Optional.empty(), 1, OptionalDouble.empty()));
    }

    @Test
    void onlyAnApprovedDecisionAllowsExposure() {
        assertEquals(1.5, new RiskDecision.Approved(1.5).exposure());
        assertEquals(0, new RiskDecision.Halted(3).exposure());
        assertEquals(0, new RiskDecision.Locked(0.51).exposure());
    }

    @Test
    void riskDecisionsRefuseImpossibleValues() {
        assertThrows(IllegalArgumentException.class, () -> new RiskDecision.Approved(-1));
        assertThrows(IllegalArgumentException.class, () -> new RiskDecision.Halted(-1));
        assertThrows(IllegalArgumentException.class, () -> new RiskDecision.Locked(0));
    }

    @Test
    void tradesNeedAQuantityAndFinancingMayBeACost() {
        assertDoesNotThrow(() -> new Fill.Bought(DAY, 10, 100, 0.4, -2.5));
        assertThrows(
                IllegalArgumentException.class, () -> new Fill.Bought(DAY, 0, 100, 0.4, 0));
        assertThrows(
                IllegalArgumentException.class,
                () -> new Fill.Sold(DAY, 10, 100, -1, 0, Fill.SellReason.REBALANCE));
        assertThrows(IllegalArgumentException.class, () -> new Fill.Held(DAY, 0, 0));
    }

    @Test
    void equalRequestsAreEqualRecords() {
        assertEquals(
                new BacktestSpec("SPY", DAY, Optional.empty()),
                new BacktestSpec(" spy ", DAY, Optional.empty()));
    }

    @ParameterizedTest
    @ValueSource(strings = {"^GSPC", "EURUSD=X", "BTC-USD", "BP.L"})
    void realTickerFormsAreAccepted(String ticker) {
        assertEquals(ticker, new BacktestSpec(ticker, DAY, Optional.empty()).ticker());
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "../SPY", "A/B", "A\\B", "SPY QQQ"})
    void unsafeTickersAreRefused(String ticker) {
        assertThrows(
                IllegalArgumentException.class,
                () -> new BacktestSpec(ticker, DAY, Optional.empty()));
    }

    @Test
    void endMustBeAfterStart() {
        assertThrows(
                IllegalArgumentException.class,
                () -> new BacktestSpec("SPY", DAY, Optional.of(DAY)));
    }

    @Test
    void holdoutTickersNeedAReason() {
        for (String ticker : Holdout.TICKERS) {
            assertThrows(
                    IllegalArgumentException.class,
                    () -> new BacktestSpec(ticker, DAY, Optional.empty()));
        }
        // Neither spelling nor an empty reason gets round it.
        assertThrows(
                IllegalArgumentException.class,
                () -> new BacktestSpec(" ewj ", DAY, Optional.empty(), Optional.of("  ")));

        BacktestSpec opened =
                new BacktestSpec("EWJ", DAY, Optional.empty(), Optional.of(" final candidate "));
        assertEquals(Optional.of("final candidate"), opened.holdoutReason());
    }

    @Test
    void aReasonIsDroppedForAnOrdinaryTicker() {
        assertEquals(
                new BacktestSpec("SPY", DAY, Optional.empty()),
                new BacktestSpec("SPY", DAY, Optional.empty(), Optional.of("not needed")));
    }

    private static Signal signal(double exposure, OptionalDouble stop) {
        return new Signal(DAY, Optional.of(Regime.SUSTAINED_BULL), exposure, stop);
    }
}
