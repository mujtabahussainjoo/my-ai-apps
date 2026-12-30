"use client";

import { useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Badge, Button, Card, Empty, ErrorNote, Hint, Input, LivePriceBar, Money, PageHeader, Select, Spinner, Stat, Table, fmt, fmtPrice } from "@/components/ui";
import type { AgentRun, Order, PairRow, Position, Trade, Valuation } from "@/lib/types";
import { useLivePrices } from "@/lib/useLivePrices";

type AgentMode = { auto_trade: boolean };

export default function DemoTerminalPage() {
  const { data: valuation, mutate: mutateValuation } = useSWR<Valuation>("/api/v1/demo/portfolio", api, { refreshInterval: 20000 });
  const { data: positions, mutate: mutatePositions } = useSWR<Position[]>("/api/v1/demo/positions", api, { refreshInterval: 20000 });
  const { data: orders, mutate: mutateOrders } = useSWR<Order[]>("/api/v1/demo/orders?limit=50", api);
  const { data: trades, mutate: mutateTrades } = useSWR<Trade[]>("/api/v1/demo/trades?limit=50", api);
  const { data: pairs } = useSWR<PairRow[]>("/api/v1/markets/pairs?limit=250", api);
  const { data: mode, mutate: mutateMode } = useSWR<AgentMode>("/api/v1/demo/agent-mode", api);

  const [pairId, setPairId] = useState("");
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [orderType, setOrderType] = useState("market");
  const [quoteAmount, setQuoteAmount] = useState("500");
  const [quantity, setQuantity] = useState("");
  const [limitPrice, setLimitPrice] = useState("");
  const [stopLoss, setStopLoss] = useState("");
  const [takeProfit, setTakeProfit] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [switching, setSwitching] = useState(false);

  const agentMode = mode?.auto_trade ?? false;

  async function setAgentMode(enabled: boolean) {
    setErr(null);
    setMsg(null);
    setSwitching(true);
    try {
      const res = await api<{ message: string }>("/api/v1/demo/agent-mode", {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
      setMsg(res.message);
      mutateMode();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Switch failed");
    } finally {
      setSwitching(false);
    }
  }

  const selectedPair = pairs?.find((p) => p.pair_id === pairId);

  async function submitOrder() {
    setErr(null);
    setMsg(null);
    if (!pairId) {
      setErr("Select a trading pair first");
      return;
    }
    setBusy(true);
    try {
      const body: Record<string, unknown> = { pair_id: pairId, side, order_type: orderType };
      if (orderType === "market") {
        if (side === "buy") body.quote_amount = quoteAmount;
        else body.quantity_base = quantity;
      } else {
        body.quantity_base = quantity;
        body.limit_price = limitPrice;
      }
      if (stopLoss) body.stop_loss = stopLoss;
      if (takeProfit) body.take_profit = takeProfit;
      const order = await api<Order>("/api/v1/demo/orders", { method: "POST", body: JSON.stringify(body) });
      setMsg(`Order ${order.status}: ${order.side} ${order.quantity_base} ${order.symbol}${order.filled_price ? ` @ ${fmtPrice(order.filled_price)}` : ""} (fee ${order.fee})`);
      mutateValuation();
      mutatePositions();
      mutateOrders();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Order failed");
    } finally {
      setBusy(false);
    }
  }

  async function closePosition(id: string) {
    setErr(null);
    try {
      await api(`/api/v1/demo/positions/${id}/close`, { method: "POST" });
      mutateValuation();
      mutatePositions();
      mutateTrades();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Close failed");
    }
  }

  async function cancelOrder(id: string) {
    setErr(null);
    try {
      await api(`/api/v1/demo/orders/${id}`, { method: "DELETE" });
      mutateOrders();
      mutateValuation();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Cancel failed");
    }
  }

  const liveSymbols = Array.from(new Set((positions ?? []).map((p) => p.symbol))).slice(0, 40);
  const { tickers: liveTickers } = useLivePrices(liveSymbols);

  // Single source of truth: the backend valuation (same prices the engine
  // trades on and the same numbers shown on Overview/Performance).
  const positionsValue = parseFloat(valuation?.positions_value ?? "0");
  const totalValue = parseFloat(valuation?.total_value ?? "0");
  const unrealized = parseFloat(valuation?.unrealized_pnl ?? "0");

  return (
    <div>
      <LivePriceBar />
      <PageHeader
        title="Demo Trading"
        subtitle="Two ways to trade with virtual money on real market prices: you decide, or the AI decides"
        actions={
          <div className="flex items-center gap-2">
            <div className="inline-flex overflow-hidden rounded border border-[#232c3d]">
              <button
                onClick={() => setAgentMode(false)}
                disabled={switching}
                className={`px-3 py-1.5 text-sm transition ${!agentMode ? "bg-blue-600/20 text-blue-400" : "text-[#8b98ad] hover:text-white"}`}
              >
                ✍ Manual
              </button>
              <button
                onClick={() => setAgentMode(true)}
                disabled={switching}
                className={`px-3 py-1.5 text-sm transition ${agentMode ? "bg-green-600/20 text-green-400" : "text-[#8b98ad] hover:text-white"}`}
              >
                🤖 Agent-trade
              </button>
            </div>
            <Hint text="Manual: you place orders yourself (or click Execute on a recommendation). Agent-trade: the AI runs its technical analysis automatically and takes demo trades for you. Every trade is tagged so you can compare who did better." />
          </div>
        }
      />

      {agentMode && (
        <AgentStatusPanel />
      )}
      {!agentMode && (
        <div className="mb-4 rounded border border-[#232c3d] bg-[#111721] p-3 text-sm text-[#8b98ad]">
          ✍ <strong>Manual mode.</strong> Place orders yourself below, or execute AI recommendations from the Recommendations page. Switch to <strong>Agent-trade</strong> (top right) to let the AI trade automatically.
        </div>
      )}

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Cash balance" value={<Money value={valuation?.cash_balance ?? 0} />} />
        <Stat label="Positions value" value={<Money value={positionsValue} />} />
        <Stat label="Total value" value={<Money value={totalValue} />} />
        <Stat
          label="Unrealized P&L"
          value={<Money value={unrealized} />}
          tone={unrealized >= 0 ? "green" : "red"}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Place order (manual)" hint="Your own order, tagged as 'Manual'. Use the Recommendations page to execute an AI signal yourself, or switch to Agent-trade mode to let the AI do it.">
          <div className="space-y-3">
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="mb-1 block text-xs text-[#8b98ad]">Pair</label>
                <Select value={pairId} onChange={(e) => setPairId(e.target.value)}>
                  <option value="">Select…</option>
                  {(pairs ?? []).slice(0, 250).map((p) => (
                    <option key={p.pair_id} value={p.pair_id}>
                      {p.symbol}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-[#8b98ad]">Side</label>
                <Select value={side} onChange={(e) => setSide(e.target.value as "buy" | "sell")}>
                  <option value="buy">Buy</option>
                  <option value="sell">Sell</option>
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-[#8b98ad]">Type</label>
                <Select value={orderType} onChange={(e) => setOrderType(e.target.value)}>
                  <option value="market">Market</option>
                  <option value="limit">Limit</option>
                </Select>
              </div>
            </div>
            {selectedPair && (
              <div className="text-xs text-[#8b98ad]">
                Market price: ${fmtPrice(selectedPair.price)} · 24h vol {fmt(selectedPair.change_pct_24h ?? 0)}%
              </div>
            )}
            <div className="grid grid-cols-2 gap-2">
              {orderType === "market" && side === "buy" && (
                <div>
                  <label className="mb-1 block text-xs text-[#8b98ad]">Amount (USDT)</label>
                  <Input value={quoteAmount} onChange={(e) => setQuoteAmount(e.target.value)} />
                </div>
              )}
              {(orderType === "limit" || side === "sell") && (
                <div>
                  <label className="mb-1 block text-xs text-[#8b98ad]">Quantity (base)</label>
                  <Input value={quantity} onChange={(e) => setQuantity(e.target.value)} placeholder="0.01" />
                </div>
              )}
              {orderType === "limit" && (
                <div>
                  <label className="mb-1 block text-xs text-[#8b98ad]">Limit price</label>
                  <Input value={limitPrice} onChange={(e) => setLimitPrice(e.target.value)} placeholder="45000" />
                </div>
              )}
              <div>
                <label className="mb-1 block text-xs text-[#8b98ad]">Stop loss (optional)</label>
                <Input value={stopLoss} onChange={(e) => setStopLoss(e.target.value)} placeholder="43000" />
              </div>
              <div>
                <label className="mb-1 block text-xs text-[#8b98ad]">Take profit (optional)</label>
                <Input value={takeProfit} onChange={(e) => setTakeProfit(e.target.value)} placeholder="50000" />
              </div>
            </div>
            <ErrorNote message={err} />
            {msg && <div className="rounded border border-green-500/30 bg-green-500/10 px-3 py-2 text-sm text-green-400">{msg}</div>}
            <Button onClick={submitOrder} disabled={busy}>
              {busy ? "Submitting…" : `Place ${side} ${orderType} order`}
            </Button>
          </div>
        </Card>

        <Card title="Open positions">
          {!positions ? (
            <Spinner />
          ) : positions.length === 0 ? (
            <Empty message="No open demo positions" />
          ) : (
            <Table head={["Symbol", "Qty", "Entry", "Price", "Value", "Unrl P&L", "SL", "TP", "By", ""]}>
              {positions.map((p) => {
                const price = p.mark_price !== null ? parseFloat(p.mark_price) : null;
                const value = p.value !== null ? parseFloat(p.value) : null;
                const unrl = p.unrealized_pnl !== null ? parseFloat(p.unrealized_pnl) : null;
                return (
                <tr key={p.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2 font-medium">{p.symbol}</td>
                  <td className="px-3 py-2">{p.quantity_base}</td>
                  <td className="px-3 py-2">{fmtPrice(p.avg_entry_price)}</td>
                  <td className="px-3 py-2">
                    {price !== null ? fmtPrice(String(price)) : "-"}
                    {liveTickers[p.symbol] && <span className="ml-1 inline-block h-1.5 w-1.5 rounded-full bg-green-500 animate-pulse" />}
                  </td>
                  <td className="px-3 py-2">{value !== null ? <Money value={value} compact /> : "-"}</td>
                  <td className={`px-3 py-2 font-medium ${unrl !== null && unrl >= 0 ? "text-green-500" : "text-red-500"}`}>
                    {unrl !== null ? <Money value={unrl} compact /> : "-"}
                  </td>
                  <td className="px-3 py-2">{p.stop_loss ? fmtPrice(p.stop_loss) : "-"}</td>
                  <td className="px-3 py-2">{p.take_profit ? fmtPrice(p.take_profit) : "-"}</td>
                  <td className="px-3 py-2"><Badge text={p.taken_by === "agent" ? "AGENT" : "MANUAL"} tone={p.taken_by === "agent" ? "blue" : "gray"} /></td>
                  <td className="px-3 py-2">
                    <Button variant="danger" onClick={() => closePosition(p.id)}>
                      Close
                    </Button>
                  </td>
                </tr>
                );
              })}
            </Table>
          )}
        </Card>

        <Card title="Recent demo orders">
          {!orders ? (
            <Spinner />
          ) : orders.length === 0 ? (
            <Empty message="No orders yet" />
          ) : (
            <Table head={["Time", "Symbol", "Side", "Type", "Status", "Price", "Fee", "By", ""]}>
              {orders.map((o) => (
                <tr key={o.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2 text-xs">{new Date(o.created_at).toLocaleTimeString()}</td>
                  <td className="px-3 py-2">{o.symbol}</td>
                  <td className="px-3 py-2"><Badge text={o.side} /></td>
                  <td className="px-3 py-2">{o.order_type}</td>
                  <td className="px-3 py-2"><Badge text={o.status} /></td>
                  <td className="px-3 py-2">{o.filled_price ? fmtPrice(o.filled_price) : o.requested_price ? fmtPrice(o.requested_price) : "-"}</td>
                  <td className="px-3 py-2">{o.fee}</td>
                  <td className="px-3 py-2"><Badge text={o.taken_by === "agent" ? "AGENT" : "MANUAL"} tone={o.taken_by === "agent" ? "blue" : "gray"} /></td>
                  <td className="px-3 py-2">
                    {["pending", "open"].includes(o.status) && (
                      <button className="text-xs text-red-400" onClick={() => cancelOrder(o.id)}>
                        cancel
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </Card>

        <Card title="Closed demo trades">
          {!trades ? (
            <Spinner />
          ) : trades.length === 0 ? (
            <Empty message="No closed trades yet" />
          ) : (
            <Table head={["Closed", "Symbol", "Entry", "Exit", "Net P&L", "Reason", "By"]}>
              {trades.map((t) => (
                <tr key={t.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2 text-xs">{new Date(t.closed_at).toLocaleString()}</td>
                  <td className="px-3 py-2">{t.symbol}</td>
                  <td className="px-3 py-2">{fmtPrice(t.entry_price)}</td>
                  <td className="px-3 py-2">{fmtPrice(t.exit_price)}</td>
                  <td className={`px-3 py-2 font-medium ${parseFloat(t.net_pnl) >= 0 ? "text-green-500" : "text-red-500"}`}>
                    <Money value={t.net_pnl} compact /> ({fmt(t.pnl_pct)}%)
                  </td>
                  <td className="px-3 py-2"><Badge text={t.exit_reason} /></td>
                  <td className="px-3 py-2"><Badge text={t.taken_by === "agent" ? "AGENT" : "MANUAL"} tone={t.taken_by === "agent" ? "blue" : "gray"} /></td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </div>
  );
}

type AgentStatus = {
  state: string;
  paused_reason: string | null;
  state_updated_at: string | null;
  auto_trade: boolean;
  open_positions: number;
  agent_trades: number;
  agent_wins: number;
  agent_win_rate: number | null;
  fees_paid: number;
  strategy_params: { min_confidence_trade: number; min_risk_reward_ratio: number; trailing_stop_pct: number; version: number };
  last_reviews: { symbol: string; win: boolean; net_pnl: string; lesson: string; created_at: string }[];
};

function AgentStatusPanel() {
  const { data: status, mutate: mutateStatus } = useSWR<AgentStatus>("/api/v1/demo/agent-status", api, { refreshInterval: 20000 });
  const { data: runs, isLoading } = useSWR<AgentRun[]>("/api/v1/agents/runs?limit=1", api, { refreshInterval: 30000 });
  const run = runs?.[0];
  const [ctlBusy, setCtlBusy] = useState(false);

  async function control(enabled: boolean, alsoDisableMode = false) {
    setCtlBusy(true);
    try {
      await api("/api/v1/demo/agent-control", { method: "POST", body: JSON.stringify({ enabled }) });
      if (alsoDisableMode) {
        await api("/api/v1/demo/agent-mode", { method: "POST", body: JSON.stringify({ enabled: false }) });
      } else if (enabled) {
        await api("/api/v1/demo/agent-mode", { method: "POST", body: JSON.stringify({ enabled: true }) });
      }
      mutateStatus();
    } finally {
      setCtlBusy(false);
    }
  }
  const decisions = (run?.summary?.decisions as { pair: string; action: string; confidence: number }[] | undefined) ?? [];
  const autoExecuted = (run?.summary?.auto_executed as { symbol: string; action: string; status: string; filled_price: string | null; error: string | null }[] | undefined) ?? [];
  const taken = autoExecuted.filter((e) => e.status !== "skipped");
  const best = decisions.reduce<{ pair: string; action: string; confidence: number } | null>((acc, d) => {
    if (d.action === "STRONG_BUY" || d.action === "BUY") return acc;
    if (!acc || d.confidence > acc.confidence) return { pair: d.pair, action: d.action, confidence: d.confidence };
    return acc;
  }, null);

  return (
    <Card
      title="Agent activity"
      hint="What the AI did in its most recent analysis cycle: which coins it examined, what it decided, and whether it took any demo trades. The AI only trades when its rules produce a BUY signal — WAIT and AVOID decisions are watched, not traded."
      className="mb-4"
      actions={
        status && (
          <div className="flex items-center gap-2">
            <div className="flex items-center gap-1">
              <Badge text={status.state.toUpperCase()} tone={status.state === "running" ? "green" : "yellow"} />
              {status.state !== "running" && (
                <Hint
                  text={
                    status.paused_reason
                      ? `Paused because: ${status.paused_reason}. No new trades will open until you resume — existing positions keep their stop-loss protection. Resuming resets the loss-streak/daily-loss counters; only trades closed after the resume are judged.`
                      : "Agent paused — no new trades will open until you resume. Existing positions keep their stop-loss protection. Resuming resets the kill-switch counters; only trades closed after the resume are judged."
                  }
                />
              )}
            </div>
            {status.state === "running" ? (
              <>
                <Button variant="ghost" onClick={() => control(false)} disabled={ctlBusy}>Pause</Button>
                <Button variant="danger" onClick={() => control(false, true)} disabled={ctlBusy}>Stop</Button>
              </>
            ) : (
              <>
                <Button variant="success" onClick={() => control(true)} disabled={ctlBusy}>Resume</Button>
                <Button variant="danger" onClick={() => control(false, true)} disabled={ctlBusy}>Stop</Button>
              </>
            )}
          </div>
        )
      }
    >
      {status && (
        <div className="mb-3 grid grid-cols-2 gap-2 text-xs md:grid-cols-4">
          <div className="rounded border border-[#232c3d] p-2"><span className="text-[#8b98ad]">Agent trades</span><div className="text-sm font-semibold">{status.agent_trades} ({status.agent_wins}W{status.agent_trades - status.agent_wins}L{status.agent_win_rate !== null ? ` · ${status.agent_win_rate}%` : ""})</div></div>
          <div className="rounded border border-[#232c3d] p-2"><span className="text-[#8b98ad]">Open positions</span><div className="text-sm font-semibold">{status.open_positions}</div></div>
          <div className="rounded border border-[#232c3d] p-2"><span className="text-[#8b98ad]">Fees paid</span><div className="text-sm font-semibold">${status.fees_paid}</div></div>
          <div className="rounded border border-[#232c3d] p-2"><span className="text-[#8b98ad]">Strategy v{status.strategy_params.version}</span><div className="text-sm font-semibold">conf ≥ {status.strategy_params.min_confidence_trade} · RR ≥ {status.strategy_params.min_risk_reward_ratio} · trail {status.strategy_params.trailing_stop_pct}%</div></div>
        </div>
      )}
      {status?.last_reviews && status.last_reviews.length > 0 && (
        <div className="mb-3 rounded border border-blue-500/20 bg-blue-500/5 p-2 text-xs">
          <div className="mb-1 font-semibold uppercase text-blue-400">Learning — latest trade reviews</div>
          {status.last_reviews.map((r, i) => (
            <div key={i} className="mt-1 text-[#c6d0dd]">
              <Badge text={r.win ? "WIN" : "LOSS"} tone={r.win ? "green" : "red"} /> <strong>{r.symbol}</strong> — {r.lesson}
            </div>
          ))}
        </div>
      )}
      {isLoading || !run ? (
        <Empty message="No agent cycle has run yet. Open Agent Activity and press “Run AI analysis now” to see the AI work." />
      ) : (
        <div className="space-y-2 text-sm">
          <div className="flex flex-wrap items-center gap-2 text-xs text-[#8b98ad]">
            <Badge text={run.status} />
            <span>last check: {new Date(run.started_at).toLocaleString()}</span>
            <span>·</span>
            <span>{decisions.length} coins analyzed</span>
            <span>·</span>
            <span>{taken.length} demo trades taken</span>
          </div>

          {status?.state !== "running" && (
            <div className="rounded border border-yellow-500/30 bg-yellow-500/5 p-2 text-xs">
              <div className="font-semibold text-yellow-500">
                Agent is {status?.state} — no new trades will open until you resume.
              </div>
              {status?.paused_reason && <div className="mt-1 text-[#c6d0dd]">Reason: {status.paused_reason}</div>}
            </div>
          )}
          {taken.length > 0 ? (
            <div className="rounded border border-green-500/30 bg-green-500/5 p-2">
              <div className="mb-1 text-xs font-semibold uppercase text-green-500">Trades taken this cycle</div>
              {taken.map((e, i) => (
                <div key={i} className="flex items-center justify-between text-xs">
                  <span><Badge text={e.action} tone="green" /> {e.symbol} @ {e.filled_price ?? "-"}</span>
                  <span className="text-[#8b98ad]">tagged AGENT</span>
                </div>
              ))}
            </div>
          ) : (
            (!status || status.state === "running") && (
            <div className="rounded border border-[#2c3648] bg-[#171e2b] p-2 text-xs text-[#c6d0dd]">
              <div className="font-semibold text-yellow-500">No trades taken this cycle — no BUY signal fired.</div>
              {best && (
                <div className="mt-1">
                  Closest call: <strong>{best.pair}</strong> → {best.action} (confidence {Number(best.confidence).toFixed(0)}/100). The AI only buys when its technical analysis clears all rules; this is risk control, not a malfunction.
                </div>
              )}
              {decisions.length > 0 && (
                <div className="mt-1 text-[#8b98ad]">
                  {decisions.map((d) => `${d.pair}: ${d.action} (${Number(d.confidence).toFixed(0)})`).join(" · ")}
                </div>
              )}
            </div>
            )
          )}
          {autoExecuted.some((e) => e.error) && (
            <div className="text-xs text-[#8b98ad]">Skipped: {autoExecuted.filter((e) => e.error).map((e) => `${e.symbol} (${e.error})`).join("; ")}</div>
          )}
        </div>
      )}
    </Card>
  );
}
