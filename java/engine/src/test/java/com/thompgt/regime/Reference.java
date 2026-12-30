package com.thompgt.regime;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URISyntaxException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.OptionalDouble;
import java.util.stream.IntStream;
import java.util.stream.Stream;

/**
 * One scenario written by {@code scripts/export_java_reference.py}: bars, settings, and what the
 * Python engine made of them.
 */
record Reference(
        String name,
        PriceSeries prices,
        EngineSettings settings,
        LocalDate evaluationStart,
        Map<String, String> settingValues,
        Table stages,
        Table metrics) {

    private static final List<Reference> ALL = readAll();

    /** A CSV file by column name. */
    record Table(Map<String, List<String>> columns, int rows) {
        double[] numbers(String column) {
            return text(column).stream()
                    .mapToDouble(cell -> cell.isEmpty() ? Double.NaN : Double.parseDouble(cell))
                    .toArray();
        }

        List<String> text(String column) {
            List<String> cells = columns.get(column);
            if (cells == null) {
                throw new IllegalArgumentException("No column " + column);
            }
            return cells;
        }

        static Table read(Path file) throws IOException {
            List<String[]> lines =
                    Files.readAllLines(file).stream().map(line -> line.split(",", -1)).toList();
            Map<String, List<String>> columns = new HashMap<>();
            String[] header = lines.getFirst();
            for (int c = 0; c < header.length; c++) {
                int column = c;
                columns.put(header[c], lines.stream().skip(1).map(l -> l[column]).toList());
            }
            return new Table(columns, lines.size() - 1);
        }
    }

    /** The committed scenarios, then any real tickers exported on this machine. */
    static List<Reference> all() {
        return ALL;
    }

    private static List<Reference> readAll() {
        List<Reference> all = new ArrayList<>(committed());
        Path local = Path.of("local-reference");
        if (Files.isDirectory(local)) {
            all.addAll(readFolders(local));
        }
        return all;
    }

    static List<Reference> committed() {
        try {
            return readFolders(Path.of(Reference.class.getResource("/reference").toURI()));
        } catch (URISyntaxException e) {
            throw new IllegalStateException(e);
        }
    }

    static Reference committed(String name) {
        return committed().stream().filter(r -> r.name().equals(name)).findFirst().orElseThrow();
    }

    private static List<Reference> readFolders(Path parent) {
        try (Stream<Path> folders = Files.list(parent)) {
            return folders.sorted().map(Reference::read).toList();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private static Reference read(Path folder) {
        try {
            Table stages = Table.read(folder.resolve("stages.csv"));
            Table saved = Table.read(folder.resolve("settings.csv"));
            Map<String, String> values = new HashMap<>();
            for (int i = 0; i < saved.rows(); i++) {
                values.put(saved.text("setting").get(i), saved.text("value").get(i));
            }
            return new Reference(
                    folder.getFileName().toString(),
                    prices(stages),
                    settings(values),
                    LocalDate.parse(values.get("evaluation_start")),
                    values,
                    stages,
                    Table.read(folder.resolve("metrics.csv")));
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private static PriceSeries prices(Table stages) {
        double[] open = stages.numbers("open");
        double[] high = stages.numbers("high");
        double[] low = stages.numbers("low");
        double[] close = stages.numbers("close");
        double[] volume = stages.numbers("volume");
        List<Bar> bars =
                IntStream.range(0, stages.rows())
                        .mapToObj(
                                t ->
                                        new Bar(
                                                LocalDate.parse(stages.text("date").get(t)),
                                                open[t],
                                                high[t],
                                                low[t],
                                                close[t],
                                                volume[t]))
                        .toList();
        return PriceSeries.of(bars, stages.numbers("cash_rate"));
    }

    private static EngineSettings settings(Map<String, String> values) {
        Settings s = new Settings(values);
        return new EngineSettings(
                new EngineSettings.Account(
                        s.number("starting_balance"),
                        s.number("slippage_pct"),
                        s.number("margin_interest_rate"),
                        s.number("cash_yield_rate"),
                        s.whole("trading_days_per_year"),
                        s.number("rebalance_band")),
                new EngineSettings.RiskLimits(
                        s.number("circuit_breaker_drawdown_pct"),
                        s.whole("circuit_breaker_halt_steps"),
                        s.number("kill_switch_drawdown_pct")),
                new EngineSettings.RegimeRules(
                        s.whole("ema_fast"),
                        s.whole("ema_slow"),
                        s.whole("volume_zscore_window"),
                        s.whole("trend_window"),
                        s.whole("reclaim_window"),
                        s.whole("realized_vol_window"),
                        s.whole("realized_vol_lookback"),
                        s.number("high_vol_percentile"),
                        s.number("low_vol_percentile")),
                new EngineSettings.Sizing(
                        s.number("target_annual_vol"),
                        s.number("max_leverage"),
                        s.number("base_leverage"),
                        s.whole("vol_scalar_smoothing"),
                        s.whole("atr_window"),
                        values.get("use_atr_stop").equals("True")
                                ? OptionalDouble.of(s.number("atr_stop_multiplier"))
                                : OptionalDouble.empty(),
                        s.whole("reentry_cooldown_bars")),
                new EngineSettings.WalkForward(s.whole("train_window"), s.whole("test_window")),
                s.whole("benchmark_dma_window"));
    }

    private record Settings(Map<String, String> values) {
        double number(String name) {
            return Double.parseDouble(values.get(name));
        }

        int whole(String name) {
            return Integer.parseInt(values.get(name));
        }
    }

    List<Optional<Regime>> regimes() {
        return stages.text("regime").stream()
                .map(label -> Optional.of(label).filter(l -> !l.isEmpty()).map(Regime::fromLabel))
                .toList();
    }

    @Override
    public String toString() {
        return name;
    }
}
