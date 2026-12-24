import type { Trade } from "../api";

const number = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function TradeLog({ trades }: { trades: Trade[] }) {
  return (
    <section className="rounded-lg border border-grid bg-surface p-4">
      <h2 className="font-semibold">Trades</h2>
      {trades.length === 0 ? (
        <p className="text-sm text-muted">The strategy made no trades in this period.</p>
      ) : (
        <>
          <p className="mb-2 text-sm text-muted">{trades.length} simulated fills, newest first</p>
          <div className="max-h-96 overflow-auto" tabIndex={0} role="region" aria-label="Trade log">
            <table className="w-full text-sm tabular-nums">
              <thead className="sticky top-0 bg-surface text-muted">
                <tr>
                  <th className="py-2 text-left font-normal">Date</th>
                  <th className="py-2 pl-3 text-left font-normal">Side</th>
                  <th className="py-2 pl-3 text-right font-normal">Quantity</th>
                  <th className="py-2 pl-3 text-right font-normal">Price</th>
                  <th className="py-2 pl-3 text-right font-normal">Slippage</th>
                </tr>
              </thead>
              <tbody>
                {trades.map((t) => (
                  // The broker fills at most once per bar, so the date is unique.
                  <tr key={t.date} className="border-t border-grid">
                    <td className="py-2 whitespace-nowrap">{t.date}</td>
                    <td className="py-2 pl-3">{t.side === "buy" ? "Buy" : "Sell"}</td>
                    <td className="py-2 pl-3 text-right">{number.format(Math.abs(t.quantity))}</td>
                    <td className="py-2 pl-3 text-right">{number.format(t.price)}</td>
                    <td className="py-2 pl-3 text-right">{number.format(t.slippage_cost)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
