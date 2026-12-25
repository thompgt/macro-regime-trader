package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/** Checks against the file written by {@code scripts/export_java_reference.py}. */
class RealizedVolatilityTest {
    private static final double RELATIVE_TOLERANCE = 1e-9;
    private static final int WINDOW = 20;
    private static final int DAYS_PER_YEAR = 252;

    private record Row(String path, double close, double volatility) {}

    @ParameterizedTest
    @ValueSource(strings = {"calm", "crash", "halted"})
    void matchesPython(String path) throws IOException {
        List<Row> rows = reference(path);
        double[] actual = volatility(closes(rows));

        for (int t = 0; t < actual.length; t++) {
            double expected = rows.get(t).volatility();
            // An expected zero must be exactly zero, since the tolerance scales with it.
            // NaN needs equal handling on both sides, which assertEquals gives.
            assertEquals(
                    expected,
                    actual[t],
                    Double.isNaN(expected) ? 0 : Math.abs(expected) * RELATIVE_TOLERANCE,
                    path + ", bar " + t);
        }
    }

    @Test
    void laterBarsDoNotChangeEarlierValues() throws IOException {
        double[] close = closes(reference("crash"));
        double[] full = volatility(close);
        double[] shorter = volatility(Arrays.copyOf(close, 155));

        assertArrayEquals(Arrays.copyOf(full, 155), shorter);
    }

    @Test
    void tooLittleHistoryGivesNoValue() {
        double[] close = new double[WINDOW];
        Arrays.fill(close, 100);

        assertTrue(Arrays.stream(volatility(close)).allMatch(Double::isNaN));
        assertEquals(0, volatility(new double[0]).length);
    }

    @Test
    void refusesAWindowTooShortToMeasure() {
        assertThrows(
                IllegalArgumentException.class,
                () -> Indicators.realizedVolatility(new double[] {1, 2, 3}, 1, DAYS_PER_YEAR));
    }

    private static double[] volatility(double[] close) {
        return Indicators.realizedVolatility(close, WINDOW, DAYS_PER_YEAR);
    }

    private static double[] closes(List<Row> rows) {
        return rows.stream().mapToDouble(Row::close).toArray();
    }

    private static List<Row> reference(String path) throws IOException {
        try (InputStream file =
                RealizedVolatilityTest.class.getResourceAsStream(
                        "/reference/realized_volatility.csv")) {
            List<Row> rows =
                    new String(file.readAllBytes(), StandardCharsets.UTF_8)
                            .lines()
                            .skip(1)
                            .map(line -> line.split(",", -1))
                            .filter(cells -> cells[0].equals(path))
                            .map(cells -> new Row(cells[0], number(cells[1]), number(cells[2])))
                            .toList();
            assertTrue(rows.size() > WINDOW, "No reference data for " + path);
            return rows;
        }
    }

    private static double number(String cell) {
        return cell.isEmpty() ? Double.NaN : Double.parseDouble(cell);
    }
}
