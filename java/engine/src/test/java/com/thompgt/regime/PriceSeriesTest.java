package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;

class PriceSeriesTest {
    private static final LocalDate MONDAY = LocalDate.of(2026, 1, 5);

    private static Bar bar(int day, double close) {
        return new Bar(MONDAY.plusDays(day), close, close, close, close, 100);
    }

    // Monday, Tuesday, then a gap to Friday.
    private final PriceSeries prices =
            PriceSeries.of(
                    List.of(bar(0, 10), bar(1, 11), bar(4, 12)),
                    new double[] {0.01, Double.NaN, 0.03});

    @Test
    void readsBackItsBars() {
        assertEquals(3, prices.size());
        assertEquals(MONDAY.plusDays(4), prices.date(2));
        assertEquals(12, prices.close(2));
    }

    @Test
    void refusesBarsOutOfOrderOrRepeated() {
        assertThrows(
                IllegalArgumentException.class,
                () -> PriceSeries.of(List.of(bar(1, 10), bar(0, 11))));
        assertThrows(
                IllegalArgumentException.class,
                () -> PriceSeries.of(List.of(bar(0, 10), bar(0, 11))));
    }

    @Test
    void refusesCashRatesThatDoNotFit() {
        List<Bar> one = List.of(bar(0, 10));
        assertThrows(
                IllegalArgumentException.class, () -> PriceSeries.of(one, new double[] {0, 0}));
        assertThrows(
                IllegalArgumentException.class,
                () -> PriceSeries.of(one, new double[] {Double.POSITIVE_INFINITY}));
    }

    @Test
    void unknownCashRateFallsBack() {
        assertEquals(0.01, prices.cashRate(0, 0.02));
        assertEquals(0.02, prices.cashRate(1, 0.02));
        assertEquals(0.02, PriceSeries.of(List.of(bar(0, 10))).cashRate(0, 0.02));
    }

    @Test
    void findsTheFirstBarOnOrAfterADate() {
        assertEquals(1, prices.indexOf(MONDAY.plusDays(1)));
        assertEquals(2, prices.indexOf(MONDAY.plusDays(2)));
        assertEquals(0, prices.indexOf(MONDAY.minusDays(9)));
        assertEquals(3, prices.indexOf(MONDAY.plusDays(9)));
    }

    @Test
    void sliceKeepsColumnsTogether() {
        PriceSeries slice = prices.slice(1, 3);
        assertEquals(2, slice.size());
        assertEquals(MONDAY.plusDays(1), slice.date(0));
        assertEquals(12, slice.close(1));
        assertEquals(0.03, slice.cashRate(1, 0));
    }

    @Test
    void doesNotChangeWithTheArrayItWasGiven() {
        double[] rates = {0.01};
        PriceSeries one = PriceSeries.of(List.of(bar(0, 10)), rates);
        rates[0] = 9;
        assertEquals(0.01, one.cashRate(0, 0));
    }
}
