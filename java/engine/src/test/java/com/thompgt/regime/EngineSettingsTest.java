package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.util.OptionalDouble;
import java.util.Set;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.function.Executable;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;

class EngineSettingsTest {
    private static final Reference PYTHON_DEFAULTS = Reference.committed("cycles");

    @Test
    void defaultsAreThoseOfPython() {
        assertEquals(PYTHON_DEFAULTS.settings(), EngineSettings.defaults());
    }

    @Test
    void holdoutIsThatOfPython() {
        String python = PYTHON_DEFAULTS.settingValues().get("holdout_tickers");
        assertEquals(Set.of(python.split(" ")), Holdout.TICKERS);
    }

    @Test
    void warmupIsTheLongestLookback() {
        assertEquals(272, EngineSettings.defaults().regimeRules().warmupBars());
        assertEquals(
                400,
                new EngineSettings.RegimeRules(20, 50, 20, 400, 20, 20, 252, 0.8, 0.35)
                        .warmupBars());
    }

    static Stream<Arguments> impossible() {
        return Stream.of(
                refused("no balance", () -> new EngineSettings.Account(0, 0, 0, 0, 252, 0)),
                refused("total slippage", () -> new EngineSettings.Account(1, 1, 0, 0, 252, 0)),
                refused("missing rate", () -> new EngineSettings.Account(1, 0, Double.NaN, 0, 252, 0)),
                refused("cash rate of -100%", () -> new EngineSettings.Account(1, 0, 0, -1, 252, 0)),
                refused("no days", () -> new EngineSettings.Account(1, 0, 0, 0, 0, 0)),
                refused("negative band", () -> new EngineSettings.Account(1, 0, 0, 0, 252, -1)),
                refused("halt at any loss", () -> new EngineSettings.RiskLimits(0, 10, 0.5)),
                refused("halt for no bars", () -> new EngineSettings.RiskLimits(0.04, 0, 0.5)),
                refused("lock above 100%", () -> new EngineSettings.RiskLimits(0.04, 10, 1.1)),
                refused("lock before halt", () -> new EngineSettings.RiskLimits(0.5, 10, 0.5)),
                refused("fast is not faster", () -> rules(50, 50, 0.8, 0.35)),
                refused("ranks overlap", () -> rules(20, 50, 0.35, 0.35)),
                refused("rank above 1", () -> rules(20, 50, 1.1, 0.35)),
                refused("no exposure", () -> sizing(0, OptionalDouble.empty(), 5)),
                refused("stop at the price", () -> sizing(1, OptionalDouble.of(0), 5)),
                refused("negative wait", () -> sizing(1, OptionalDouble.empty(), -1)),
                refused("no test bars", () -> new EngineSettings.WalkForward(300, 0)));
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("impossible")
    void impossibleSettingsAreRefused(String name, Executable create) {
        assertThrows(IllegalArgumentException.class, create);
    }

    private static Arguments refused(String name, Executable create) {
        return Arguments.of(name, create);
    }

    private static EngineSettings.RegimeRules rules(int fast, int slow, double high, double low) {
        return new EngineSettings.RegimeRules(fast, slow, 20, 200, 20, 20, 252, high, low);
    }

    private static EngineSettings.Sizing sizing(double base, OptionalDouble stop, int wait) {
        return new EngineSettings.Sizing(0.16, 1.6, base, 10, 14, stop, wait);
    }
}
