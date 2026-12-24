import { useEffect, useRef, useSyncExternalStore } from "react";
import uPlot from "uplot";

/** Resolves a CSS custom property to a color a canvas can use. */
export type Color = (variable: string) => string;

const darkMode = () => window.matchMedia("(prefers-color-scheme: dark)");

function useDarkMode(): boolean {
  return useSyncExternalStore(
    (notify) => {
      const query = darkMode();
      query.addEventListener("change", notify);
      return () => query.removeEventListener("change", notify);
    },
    () => darkMode().matches,
  );
}

// Shared by every plot on the page, so the crosshair moves across all of them.
const cursorSync = uPlot.sync("backtest");

export interface PlotProps {
  data: uPlot.AlignedData;
  height: number;
  label: string;
  /** Must be stable between renders (module constant or useCallback): a new one rebuilds the plot. */
  options: (color: Color) => Pick<uPlot.Options, "series" | "scales" | "hooks"> & {
    yAxis: uPlot.Axis;
  };
  onHover: (index: number | null) => void;
}

/** A uPlot time chart with the page's theme, a synced crosshair and automatic width. */
export function Plot({ data, height, label, options, onHover }: PlotProps) {
  const host = useRef<HTMLDivElement>(null);
  const dark = useDarkMode();

  useEffect(() => {
    const el = host.current!;
    const color: Color = (variable) => {
      el.style.color = `var(${variable})`;
      const resolved = getComputedStyle(el).color;
      el.style.color = "";
      return resolved;
    };
    const { yAxis, hooks, ...rest } = options(color);
    const axis: uPlot.Axis = {
      stroke: color("--muted"),
      font: "12px system-ui, sans-serif",
      grid: { stroke: color("--grid"), width: 1 },
      ticks: { show: false },
    };
    const plot = new uPlot(
      {
        ...rest,
        width: el.clientWidth,
        height,
        // Bars are calendar dates. Local time would shift them by a day in the Americas.
        tzDate: (ts) => uPlot.tzDate(new Date(ts * 1000), "Etc/UTC"),
        legend: { show: false },
        cursor: {
          y: false,
          // Zooming would leave the metrics describing a different period than the charts.
          drag: { x: false, y: false },
          sync: { key: cursorSync.key },
        },
        axes: [
          { ...axis, grid: { show: false } },
          { ...axis, size: 64, ...yAxis },
        ],
        hooks: { ...hooks, setCursor: [(u) => onHover(u.cursor.idx ?? null)] },
      },
      data,
      el,
    );
    const resize = new ResizeObserver(() => plot.setSize({ width: el.clientWidth, height }));
    resize.observe(el);
    return () => {
      resize.disconnect();
      plot.destroy();
    };
  }, [data, height, options, onHover, dark]);

  return <div ref={host} role="img" aria-label={label} className="w-full" />;
}
