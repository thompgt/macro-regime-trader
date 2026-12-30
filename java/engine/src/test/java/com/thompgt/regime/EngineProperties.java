package com.thompgt.regime;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Arrays;
import java.util.List;
import java.util.OptionalDouble;
import net.jqwik.api.Arbitraries;
import net.jqwik.api.Arbitrary;
import net.jqwik.api.Combinators;
import net.jqwik.api.ForAll;
import net.jqwik.api.Property;
import net.jqwik.api.Provide;
import net.jqwik.api.constraints.IntRange;

/** Rules that must hold whatever the prices do. */
class EngineProperties {
    private static final EngineSettings DEFAULTS = EngineSettings.defaults();

    record Step(double logReturn, double target, OptionalDouble stopDistance, double cashRate) {}

    @Provide
    Arbitrary<List<Step>> steps() {
        return steps(-0.5);
    }

    /** Includes falls of up to 95% in a day, which wipe out an account that borrows. */
    @Provide
    Arbitrary<List<Step>> stepsWithCrashes() {
        return steps(-3);
    }

    private static Arbitrary<List<Step>> steps(double worstLogReturn) {
        return Combinators.combine(
                        Arbitraries.doubles().between(worstLogReturn, 0.5),
                        Arbitraries.of(0.0, 0.3, 0.8, 1.0, 1.5, 1.6),
                        Arbitraries.of(
                                OptionalDouble.empty(),
                                OptionalDouble.of(0.02),
                                OptionalDouble.of(0.2)),
                        Arbitraries.doubles().between(0, 0.1))
                .as(Step::new)
                .list()
                .ofMinSize(1)
                .ofMaxSize(60);
    }

    @Provide
    Arbitrary<PriceSeries> prices() {
        return Arbitraries.doubles()
                .between(-0.08, 0.08)
                .array(double[].class)
                .ofMinSize(130)
                .ofMaxSize(320)
                .map(returns -> Paths.of(returns.length, t -> returns[t]));
    }

    @Property(tries = 500)
    void theLedgerExplainsTheAccount(@ForAll("stepsWithCrashes") List<Step> steps) {
        Broker broker = new Broker(DEFAULTS.account());
        double cash = DEFAULTS.account().startingBalance();
        double shares = 0;
        double price = 100;
        for (Step step : steps) {
            price *= Math.exp(step.logReturn());
            double close = price;
            OptionalDouble stop =
                    step.stopDistance().isPresent()
                            ? OptionalDouble.of(close * (1 - step.stopDistance().getAsDouble()))
                            : OptionalDouble.empty();
            Fill fill = broker.step(Paths.day(0), close, step.target(), stop, step.cashRate());

            cash += fill.financing();
            switch (fill) {
                case Fill.Bought bought -> {
                    cash -= bought.quantity() * bought.price();
                    shares += bought.quantity();
                }
                case Fill.Sold sold -> {
                    cash += sold.quantity() * sold.price();
                    shares -= sold.quantity();
                }
                case Fill.Held _ -> {}
            }
            assertEquals(cash, broker.cash(), 1e-6);
            assertEquals(shares, broker.shares(), 1e-6);
            assertTrue(broker.shares() >= 0, "never short");
            assertTrue(broker.shares() > 0 || broker.stop().isEmpty(), "no stop without shares");
            if (broker.shares() == 0 && broker.cash() < 0) {
                double debt = broker.cash();
                broker.step(Paths.day(0), close, 1.5, OptionalDouble.empty(), 0.05);
                assertEquals(debt, broker.equity(close), "a wiped-out account stays closed");
            }
        }
    }

    @Property(tries = 500)
    void exposureEndsNearItsTargetOrStoppedOut(@ForAll("steps") List<Step> steps) {
        Broker broker = new Broker(DEFAULTS.account());
        double price = 100;
        for (Step step : steps) {
            price *= Math.exp(step.logReturn());
            broker.step(Paths.day(0), price, step.target(), OptionalDouble.empty(), step.cashRate());
            double drift = Math.abs(broker.exposure(price) - step.target());
            // Slippage moves exposure a little further than the band itself.
            assertTrue(drift <= DEFAULTS.account().rebalanceBand() + 0.01, "drift " + drift);
            if (step.target() == 0) {
                assertEquals(0, broker.shares());
            }
        }
    }

    @Property(tries = 60)
    void laterBarsNeverChangeEarlierResults(
            @ForAll("prices") PriceSeries prices, @ForAll @IntRange(min = 1, max = 129) int cut) {
        Backtest backtest = new Backtest(DEFAULTS);
        int kept = prices.size() - cut;
        BacktestResult all = backtest.run(prices);
        BacktestResult early = backtest.run(prices.slice(0, kept));

        assertArrayEquals(Arrays.copyOf(all.equity(), kept), early.equity());
        assertEquals(all.regimes().subList(0, kept), early.regimes());
        assertEquals(all.fills().subList(0, kept), early.fills());
    }

    @Property(tries = 60)
    void metricsStayInRangeAndIgnoreTheSizeOfTheAccount(@ForAll("prices") PriceSeries prices) {
        double[] rates = new double[prices.size()];
        Metrics metrics = Metrics.of(prices.close, rates, 252);
        assertTrue(metrics.maxDrawdown() <= 0 && metrics.maxDrawdown() > -1);
        assertTrue(metrics.winRate() >= 0 && metrics.winRate() <= 1);

        double[] doubled = Arrays.stream(prices.close).map(close -> close * 2).toArray();
        assertEquals(metrics, Metrics.of(doubled, rates, 252));
    }

    @Property(tries = 200)
    void ranksAreFractions(@ForAll("prices") PriceSeries prices) {
        for (double rank : Indicators.rollingRank(prices.close, 50, 10)) {
            assertTrue(Double.isNaN(rank) || (rank > 0 && rank <= 1));
        }
    }
}
