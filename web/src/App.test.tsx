import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import type { Backtest } from "./api";
import { yearsBefore } from "./format";

// jsdom has no canvas. The charts themselves are checked in a real browser.
vi.mock("./components/Plot", () => ({
  Plot: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}));

const metrics = (total_return: number, sharpe_ratio: number, max_drawdown: number) => ({
  total_return,
  sharpe_ratio,
  max_drawdown,
  win_rate: 0.5,
});
const curves = { strategy: [1, 2], buy_and_hold: [1, 3], dma_crossover: [1, 1.5] };

const backtest: Backtest = {
  ticker: "SPY",
  dates: ["2024-01-02", "2024-01-03"],
  equity: curves,
  drawdown: { strategy: [0, 0], buy_and_hold: [0, 0], dma_crossover: [0, 0] },
  exposure: [0, 1.5],
  regimes: [null, "structural_bear"],
  current_regime: "structural_bear",
  metrics: {
    strategy: metrics(2.51, 0.62, -0.24),
    buy_and_hold: metrics(3.35, 0.67, -0.34),
    dma_crossover: metrics(1.47, 0.53, -0.23),
  },
  sharpe_vs_buy_and_hold: {
    difference: -0.05,
    low: -0.47,
    high: 0.35,
    p_value: 0.8,
    significant: false,
  },
  trades: [
    { date: "2024-01-03", side: "sell", quantity: -5, price: 470, slippage_cost: 1, reason: "" },
  ],
};

const reply = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status }));
const fetchMock = vi.fn<typeof fetch>();
const requested = (call: number) =>
  new URL(String(fetchMock.mock.calls[call]![0]), "http://test").searchParams;

beforeEach(() => {
  fetchMock.mockReset().mockImplementation(() => reply(200, backtest));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

test("runs SPY over five years on load, without an end date", async () => {
  render(<App />);
  await screen.findByRole("heading", { name: /SPY/ });
  expect(requested(0).get("ticker")).toBe("SPY");
  expect(requested(0).get("start")).toBe(yearsBefore(5));
  expect(requested(0).has("end")).toBe(false);
});

test("says plainly what beat buy and hold, and that the Sharpe gap is noise", async () => {
  render(<App />);
  expect(await screen.findByText(/1 of 3 measures \(drawdown\)/)).toBeTruthy();
  expect(screen.getByText(/too uncertain to tell from chance/)).toBeTruthy();
  expect(screen.getByText(/-84\.0 pts/)).toBeTruthy();
  expect(screen.getByText(/\+10\.0 pts/)).toBeTruthy();
});

test("shows every chart, the current regime and the trades", async () => {
  render(<App />);
  await screen.findByRole("heading", { name: /SPY/ });
  expect(screen.getAllByRole("img")).toHaveLength(4);
  expect(screen.getByText("Now").closest("tr")!.textContent).toContain("Structural bear");
  const log = within(screen.getByRole("region", { name: "Trade log" }));
  expect(log.getByText("Sell")).toBeTruthy();
  expect(log.getByText("5.00")).toBeTruthy();
});

test("submits the edited form", async () => {
  const user = userEvent.setup();
  render(<App />);
  await screen.findByRole("heading", { name: /SPY/ });
  await user.clear(screen.getByLabelText("Ticker"));
  await user.type(screen.getByLabelText("Ticker"), " qqq ");
  await user.click(screen.getByRole("button", { name: "10Y" }));
  await user.click(screen.getByRole("button", { name: "Run backtest" }));
  expect(requested(1).get("ticker")).toBe("qqq");
  expect(requested(1).get("start")).toBe(yearsBefore(10));
});

test("replaces the results with the server's message when a run fails", async () => {
  const user = userEvent.setup();
  render(<App />);
  await screen.findByRole("heading", { name: /SPY/ });
  fetchMock.mockImplementation(() => reply(422, { detail: "'../X' is not a valid ticker symbol" }));
  await user.click(screen.getByRole("button", { name: "Run backtest" }));
  expect((await screen.findByRole("alert")).textContent).toContain("not a valid ticker");
  expect(screen.queryByRole("heading", { name: /SPY/ })).toBeNull();
});

test("reads FastAPI's list-shaped validation errors", async () => {
  fetchMock.mockImplementation(() =>
    reply(422, { detail: [{ loc: ["query", "start"], msg: "Input should be a valid date" }] }),
  );
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain(
    "start: Input should be a valid date",
  );
});

test("explains an unreachable server", async () => {
  fetchMock.mockImplementation(() => Promise.resolve(new Response("", { status: 502 })));
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toContain("mrt serve");
});
