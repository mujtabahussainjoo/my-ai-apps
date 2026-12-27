"use client";

import { useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Badge, Button, Card, Empty, ErrorNote, Input, PageHeader, Select, Spinner, Stat, Table, fmtPrice } from "@/components/ui";
import type { LiveStatus, LiveOrder, LiveTrade, PairRow } from "@/lib/types";

type Qualification = {
  qualified: boolean;
  checks: { key: string; label: string; passed: boolean; value: number | string; threshold: number | string }[];
};

export default function LiveTerminalPage() {
  const { data: status, mutate: mutateStatus } = useSWR<LiveStatus>("/api/v1/live/status", api, { refreshInterval: 30000 });
  const { data: qual } = useSWR<Qualification>("/api/v1/live/qualification", api, { refreshInterval: 60000 });
  const { data: orders, mutate: mutateOrders } = useSWR<LiveOrder[]>("/api/v1/live/orders", api);
  const { data: trades } = useSWR<LiveTrade[]>("/api/v1/live/trades", api);
  const { data: pairs } = useSWR<PairRow[]>("/api/v1/markets/pairs?limit=250", api);

  const [phrase, setPhrase] = useState("");
  const [pairId, setPairId] = useState("");
  const [side, setSide] = useState("buy");
  const [quoteAmount, setQuoteAmount] = useState("100");
  const [staged, setStaged] = useState<{ order_id: string; confirmation_token: string; message: string } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function activate() {
    setErr(null);
    setMsg(null);
    setBusy(true);
    try {
      await api("/api/v1/live/activate", { method: "POST", body: JSON.stringify({ confirmation_phrase: phrase }) });
      setMsg("Live trading activated. Two-step confirmation is required for every order.");
      mutateStatus();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Activation failed");
    } finally {
      setBusy(false);
    }
  }

  async function deactivate() {
    await api("/api/v1/live/deactivate", { method: "POST" });
    mutateStatus();
  }

  async function stageOrder() {
    setErr(null);
    setMsg(null);
    setBusy(true);
    try {
      const res = await api<{ order_id: string; confirmation_token: string; message: string }>("/api/v1/live/orders", {
        method: "POST",
        body: JSON.stringify({ pair_id: pairId, side, order_type: "market", quote_amount: quoteAmount }),
      });
      setStaged(res);
      mutateOrders();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Staging failed");
    } finally {
      setBusy(false);
    }
  }

  async function confirmOrder() {
    if (!staged) return;
    setErr(null);
    setBusy(true);
    try {
      const order = await api<LiveOrder>(`/api/v1/live/orders/${staged.order_id}/confirm`, {
        method: "POST",
        body: JSON.stringify({ confirmation_token: staged.confirmation_token }),
      });
      setMsg(`Order ${order.status} on exchange (id ${order.exchange_order_id ?? "-"})`);
      setStaged(null);
      mutateOrders();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Confirmation failed");
      setStaged(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Live Trading Terminal"
        subtitle="Real spot orders — disabled by default, activated explicitly, confirmed twice"
        actions={
          status?.account_trading_enabled ? (
            <Button variant="danger" onClick={deactivate}>
              Deactivate live trading
            </Button>
          ) : null
        }
      />

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat
          label="Global kill switch"
          value={<Badge text={status?.globally_enabled ? "ENABLED" : "DISABLED"} tone={status?.globally_enabled ? "yellow" : "gray"} />}
          sub="LIVE_TRADING_ENABLED in .env"
        />
        <Stat
          label="Account"
          value={<Badge text={status?.account_trading_enabled ? "ARMED" : "LOCKED"} tone={status?.account_trading_enabled ? "red" : "green"} />}
          sub="explicit activation required"
        />
        <Stat label="Max order" value={`$${fmtPrice(status?.max_order_usdt)}`} sub="hard cap per order" />
        <Stat label="Connections" value={String(status?.connections.length ?? 0)} sub="encrypted at rest" />
      </div>

      <ErrorNote message={err} />
      {msg && <div className="mb-4 rounded border border-green-500/30 bg-green-500/10 px-3 py-2 text-sm text-green-400">{msg}</div>}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Strategy qualification (demo → live gate)">
          {!qual ? (
            <Spinner />
          ) : (
            <div className="space-y-2">
              <div className={`rounded px-3 py-2 text-sm font-medium ${qual.qualified ? "bg-green-500/10 text-green-500" : "bg-yellow-500/10 text-yellow-500"}`}>
                {qual.qualified ? "Qualified — live trading can be activated" : "Not qualified yet — keep proving the strategy in demo"}
              </div>
              {qual.checks.map((c) => (
                <div key={c.key} className="flex items-center justify-between rounded border border-[#232c3d] px-3 py-2 text-sm">
                  <span className="flex items-center gap-2">
                    <span className={c.passed ? "text-green-500" : "text-red-500"}>{c.passed ? "PASS" : "FAIL"}</span>
                    <span>{c.label}</span>
                  </span>
                  <span className="text-xs text-[#8b98ad]">
                    {String(c.value)}{typeof c.threshold === "number" ? ` / ${c.threshold}` : ""}
                  </span>
                </div>
              ))}
              <p className="text-xs text-[#5b687c]">
                Measured on your demo account record: fees and slippage included. Thresholds are configurable via
                LIVE_QUAL_* environment settings. Passing does not guarantee future profitability.
              </p>
            </div>
          )}
        </Card>

        <Card title="Activation">
          <p className="mb-3 text-xs text-[#8b98ad]">
            Live trading is locked by default. To activate: set <code className="text-blue-400">LIVE_TRADING_ENABLED=true</code> in the
            backend configuration, then type the exact phrase below. Spot orders only — the system never uses leverage, margin,
            derivatives or short selling.
          </p>
          <Input
            placeholder="Type: ENABLE LIVE SPOT TRADING"
            value={phrase}
            onChange={(e) => setPhrase(e.target.value)}
          />
          <div className="mt-3">
            <Button variant="danger" onClick={activate} disabled={busy || status?.account_trading_enabled}>
              Activate live trading
            </Button>
          </div>
          <p className="mt-3 text-xs text-[#5b687c]">
            Configure exchange API keys on the <a href="/exchanges" className="text-blue-400">Exchanges page</a>. Keys are encrypted
            at rest and never returned to the browser.
          </p>
        </Card>

        <Card title="Place live order (two-step confirmation)">
          {status?.account_trading_enabled ? (
            <div className="space-y-3">
              <div className="grid grid-cols-3 gap-2">
                <Select value={pairId} onChange={(e) => setPairId(e.target.value)}>
                  <option value="">Pair…</option>
                  {(pairs ?? []).slice(0, 250).map((p) => (
                    <option key={p.pair_id} value={p.pair_id}>{p.symbol}</option>
                  ))}
                </Select>
                <Select value={side} onChange={(e) => setSide(e.target.value)}>
                  <option value="buy">Buy</option>
                  <option value="sell">Sell</option>
                </Select>
                <Input value={quoteAmount} onChange={(e) => setQuoteAmount(e.target.value)} placeholder="USDT amount" />
              </div>
              <Button variant="danger" onClick={stageOrder} disabled={busy || !pairId}>
                Stage order → review
              </Button>
              {staged && (
                <div className="rounded border border-yellow-500/30 bg-yellow-500/5 p-3">
                  <div className="mb-1 text-xs font-semibold uppercase text-yellow-500">Confirm execution</div>
                  <p className="text-xs text-[#8b98ad]">{staged.message}</p>
                  <p className="mt-2 text-xs">
                    Token: <code className="text-red-400">{staged.confirmation_token}</code>
                  </p>
                  <div className="mt-2">
                    <Button variant="danger" onClick={confirmOrder} disabled={busy}>
                      I confirm this real order
                    </Button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <Empty message="Live trading is locked. Activate above (and enable the global flag) to stage orders." />
          )}
        </Card>

        <Card title="Live orders">
          {!orders ? (
            <Spinner />
          ) : orders.length === 0 ? (
            <Empty message="No live orders yet" />
          ) : (
            <Table head={["Time", "Symbol", "Side", "Status", "Exchange ID", "Price"]}>
              {orders.map((o) => (
                <tr key={o.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2 text-xs">{new Date(o.created_at).toLocaleString()}</td>
                  <td className="px-3 py-2">{o.symbol}</td>
                  <td className="px-3 py-2"><Badge text={o.side} /></td>
                  <td className="px-3 py-2"><Badge text={o.status} /></td>
                  <td className="px-3 py-2 text-xs">{o.exchange_order_id ?? "-"}</td>
                  <td className="px-3 py-2">{o.filled_price ? fmtPrice(o.filled_price) : "-"}</td>
                </tr>
              ))}
            </Table>
          )}
        </Card>

        <Card title="Live trades">
          {!trades ? (
            <Spinner />
          ) : trades.length === 0 ? (
            <Empty message="No live trades yet" />
          ) : (
            <Table head={["Closed", "Symbol", "Side", "Price", "Qty", "Fees"]}>
              {trades.map((t) => (
                <tr key={t.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2 text-xs">{new Date(t.closed_at).toLocaleString()}</td>
                  <td className="px-3 py-2">{t.symbol}</td>
                  <td className="px-3 py-2">{t.side}</td>
                  <td className="px-3 py-2">{fmtPrice(t.exit_price)}</td>
                  <td className="px-3 py-2">{t.quantity_base}</td>
                  <td className="px-3 py-2">{t.fees}</td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </div>
  );
}
