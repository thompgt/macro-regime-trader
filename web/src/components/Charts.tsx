import { useCallback, useMemo, useState, type ReactNode } from "react";
import type uPlot from "uplot";
import type { Backtest, Model } from "../api";
import { compactDollars, dollars, MODELS, multiple, percent, REGIMES } from "../format";
import { Plot, type PlotProps } from "./Plot";

function Panel({
  title,
  note,
  readout,
  children,
}: {
  title: string;
  note: string;
  readout: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-lg border border-grid bg-surface p-4">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <div>
          <h2 className="font-semibold">{title}</h2>
          <p className="text-sm text-muted">{note}</p>
        </div>
        <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm tabular-nums">{readout}</div>
      </div>
      {children}
    </section>
  );
}

function Key({ color, label, value }: { color?: string; label: string; value: string }) {
  return (
    <span className="flex items-center gap-2">
      {color && <span className="h-0.5 w-4" style={{ background: `var(${color})` }} />}
      <span className="text-muted">{label}</span>
      <strong className="font-semibold">{value}</strong>
    </span>
  );
}

type OptionsFor = PlotProps["options"];

/** One line per model. */
const modelLines =
  (format: (v: number) => string, range?: uPlot.Scale.Range): OptionsFor =>
  (color) => ({
    series: [
      {},
      ...MODELS.map((m) => ({
        label: m.label,
        stroke: color(m.color),
        width: 2,
        points: { show: false },
      })),
    ],
    scales: { y: { range } },
    yAxis: { values: (_u, ticks) => ticks.map(format) },
  });

const equityOptions = modelLines(compactDollars);
const drawdownOptions = modelLines(
  (v) => percent(v, 0),
  (_u, min) => [Math.min(min * 1.05, -0.01), 0],
);

const exposureOptions: OptionsFor = (color) => ({
  series: [
    {},
    {
      label: "Exposure",
      stroke: color("--strategy"),
      fill: color("--strategy").replace("rgb(", "rgba(").replace(")", ", 0.15)"),
      width: 2,
      points: { show: false },
    },
  ],
  scales: { y: { range: (_u, _min, max) => [0, Math.max(max * 1.05, 1)] } },
  yAxis: { values: (_u, ticks) => ticks.map((v) => `${v.toFixed(1)}x`) },
});

const lane = (index: number) => REGIMES.length - 1 - index;

function pick(values: Record<Model, number[]>): number[][] {
  return MODELS.map((m) => values[m.key]);
}

export function Charts({ backtest }: { backtest: Backtest }) {
  const { dates, equity, drawdown, exposure, regimes } = backtest;
  const [hovered, setHovered] = useState<number | null>(null);
  // A stale index can outlive a longer result for one render.
  const at = Math.min(hovered ?? dates.length - 1, dates.length - 1);

  const plots = useMemo(() => {
    const x = dates.map((d) => Date.parse(d) / 1000);
    const lanes = regimes.map((r) => {
      const index = REGIMES.findIndex((known) => known.key === r);
      return index < 0 ? null : lane(index) + 0.5;
    });
    return {
      equity: [x, ...pick(equity)] as uPlot.AlignedData,
      drawdown: [x, ...pick(drawdown)] as uPlot.AlignedData,
      exposure: [x, exposure] as uPlot.AlignedData,
      regimes: [x, lanes] as uPlot.AlignedData,
    };
  }, [dates, equity, drawdown, exposure, regimes]);

  // Each regime gets its own labelled row, so telling them apart never depends on color.
  const regimeOptions = useCallback<OptionsFor>(
    (color) => ({
      series: [{}, { paths: () => null, points: { show: false } }],
      scales: { y: { range: [0, REGIMES.length] } },
      yAxis: {
        splits: () => REGIMES.map((_, i) => lane(i) + 0.5),
        values: () => REGIMES.map((r) => r.short),
        grid: { show: false },
      },
      hooks: {
        draw: [
          (u) => {
            const [x, lanes] = u.data as [number[], (number | null)[]];
            const row = u.bbox.height / REGIMES.length;
            u.ctx.save();
            u.ctx.fillStyle = color("--strategy");
            for (let start = 0; start < x.length; ) {
              let next = start + 1;
              while (next < x.length && lanes[next] === lanes[start]) next++;
              const value = lanes[start];
              if (value != null) {
                const left = u.valToPos(x[start]!, "x", true);
                const right = u.valToPos(x[Math.min(next, x.length - 1)]!, "x", true);
                const middle = u.valToPos(value, "y", true);
                u.ctx.fillRect(left, middle - row * 0.35, Math.max(right - left, 1), row * 0.7);
              }
              start = next;
            }
            u.ctx.restore();
          },
        ],
      },
    }),
    [],
  );

  const day = <Key label={hovered === null ? "Latest" : "Date"} value={dates[at]!} />;
  const modelKeys = (values: Record<Model, number[]>, format: (v: number) => string) =>
    MODELS.map((m) => (
      <Key key={m.key} color={m.color} label={m.label} value={format(values[m.key][at]!)} />
    ));
  const regime = REGIMES.find((r) => r.key === regimes[at]);

  return (
    <div className="space-y-4">
      <Panel
        title="Equity"
        note="Growth of the same starting balance"
        readout={
          <>
            {day}
            {modelKeys(equity, dollars)}
          </>
        }
      >
        <Plot
          data={plots.equity}
          height={300}
          label="Equity over time for the strategy and both benchmarks"
          options={equityOptions}
          onHover={setHovered}
        />
      </Panel>
      <Panel
        title="Drawdown"
        note="Fall from each model's own peak"
        readout={
          <>
            {day}
            {modelKeys(drawdown, percent)}
          </>
        }
      >
        <Plot
          data={plots.drawdown}
          height={200}
          label="Drawdown over time for the strategy and both benchmarks"
          options={drawdownOptions}
          onHover={setHovered}
        />
      </Panel>
      <Panel
        title="Exposure"
        note="Share of equity invested. Above 1x is borrowed; 0x is all cash"
        readout={
          <>
            {day}
            <Key label="Strategy" value={multiple(exposure[at]!)} />
          </>
        }
      >
        <Plot
          data={plots.exposure}
          height={160}
          label="Strategy exposure over time"
          options={exposureOptions}
          onHover={setHovered}
        />
      </Panel>
      <Panel
        title="Regime"
        note="How the engine classified each day"
        readout={
          <>
            {day}
            <Key label="Regime" value={regime?.label ?? "Not classified"} />
          </>
        }
      >
        <Plot
          data={plots.regimes}
          height={150}
          label="Detected regime over time"
          options={regimeOptions}
          onHover={setHovered}
        />
      </Panel>
    </div>
  );
}
