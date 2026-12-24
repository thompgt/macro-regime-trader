import { useState, type FormEvent } from "react";
import type { BacktestQuery } from "../api";
import { yearsBefore } from "../format";

const PRESETS = [1, 5, 10, 20];
const field = "rounded-md border border-axis bg-surface px-3 py-2";

export function QueryForm({
  initial,
  loading,
  onRun,
}: {
  initial: BacktestQuery;
  loading: boolean;
  onRun: (query: BacktestQuery) => void;
}) {
  const [form, setForm] = useState(initial);
  const set = (change: Partial<BacktestQuery>) => setForm({ ...form, ...change });

  function submit(event: FormEvent) {
    event.preventDefault();
    // A new object every time, so pressing Run again retries after an error.
    onRun({ ...form, ticker: form.ticker.trim() });
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-4">
      <div className="grid gap-1 text-sm">
        <span id="period" className="text-muted">
          Period
        </span>
        <div role="group" aria-labelledby="period" className="flex gap-1">
          {PRESETS.map((years) => {
            const start = yearsBefore(years);
            const active = form.start === start && form.end === "";
            return (
              <button
                key={years}
                type="button"
                aria-pressed={active}
                onClick={() => set({ start, end: "" })}
                className={`${field} cursor-pointer ${active ? "border-ink font-semibold" : "text-muted"}`}
              >
                {years}Y
              </button>
            );
          })}
        </div>
      </div>
      <label className="grid gap-1 text-sm">
        <span className="text-muted">Start</span>
        <input
          type="date"
          required
          className={field}
          value={form.start}
          onChange={(e) => set({ start: e.target.value })}
        />
      </label>
      <label className="grid gap-1 text-sm">
        <span className="text-muted">End (optional)</span>
        <input
          type="date"
          className={field}
          value={form.end}
          onChange={(e) => set({ end: e.target.value })}
        />
      </label>
      <label className="grid gap-1 text-sm">
        <span className="text-muted">Ticker</span>
        <input
          required
          maxLength={20}
          spellCheck={false}
          autoComplete="off"
          className={`${field} w-28 uppercase`}
          value={form.ticker}
          onChange={(e) => set({ ticker: e.target.value })}
        />
      </label>
      <button
        type="submit"
        disabled={loading}
        className="cursor-pointer rounded-md bg-ink px-4 py-2 text-sm font-semibold text-page disabled:cursor-default disabled:opacity-50"
      >
        {loading ? "Running…" : "Run backtest"}
      </button>
    </form>
  );
}
