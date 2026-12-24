import type { Model, Regime } from "./api";

export const MODELS: { key: Model; label: string; color: string }[] = [
  { key: "strategy", label: "Strategy", color: "--strategy" },
  { key: "buy_and_hold", label: "Buy & hold", color: "--buy-hold" },
  { key: "dma_crossover", label: "200-day average", color: "--dma" },
];

export const REGIMES: { key: Regime; label: string; short: string; meaning: string }[] = [
  { key: "sustained_bull", label: "Sustained bull", short: "Bull", meaning: "Uptrend, volatility not extreme" },
  {
    key: "compressed_liquidity",
    label: "Compressed liquidity",
    short: "Quiet",
    meaning: "Low volatility, volume not expanding",
  },
  {
    key: "volatile_distribution",
    label: "Volatile distribution",
    short: "Volatile",
    meaning: "Choppy, or a rebound the trend has not confirmed",
  },
  {
    key: "structural_bear",
    label: "Structural bear",
    short: "Bear",
    meaning: "Broken trend; the strategy holds cash",
  },
];

const signed = (text: string, value: number) => (value > 0 ? `+${text}` : text);

export const percent = (value: number, digits = 1) => `${(value * 100).toFixed(digits)}%`;
export const signedPoints = (value: number) =>
  `${signed((value * 100).toFixed(1), value)} pts`;
export const signedNumber = (value: number) => signed(value.toFixed(2), value);
export const multiple = (value: number) => `${value.toFixed(2)}x`;

const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});
export const dollars = (value: number) => usd.format(value);

const compactUsd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
});
export const compactDollars = (value: number) => compactUsd.format(value);

/** Local-calendar YYYY-MM-DD, `years` before `from`. */
export function yearsBefore(years: number, from = new Date()): string {
  const d = new Date(from.getFullYear() - years, from.getMonth(), from.getDate());
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
