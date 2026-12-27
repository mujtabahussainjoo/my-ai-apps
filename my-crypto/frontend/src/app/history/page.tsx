"use client";

import { useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Badge, Card, Empty, PageHeader, Select, Spinner, Table, fmt, fmtPrice } from "@/components/ui";
import type { Order, Recommendation, Trade } from "@/lib/types";

export default function HistoryPage() {
  const [tab, setTab] = useState<"trades" | "orders" | "recommendations">("trades");
  const { data: trades } = useSWR<Trade[]>("/api/v1/demo/trades?limit=200", api);
  const { data: orders } = useSWR<Order[]>("/api/v1/demo/orders?limit=200", api);
  const { data: recs } = useSWR<Recommendation[]>("/api/v1/recommendations?limit=200", api);

  return (
    <div>
      <PageHeader
        title="Trade History"
        subtitle="Full audit trail: orders, closed trades and every AI recommendation (including rejected)"
      />
      <div className="mb-4 flex gap-1 rounded border border-[#232c3d] p-1 text-sm w-fit">
        {(
          [
            ["trades", "Closed trades"],
            ["orders", "Orders"],
            ["recommendations", "AI recommendations"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`rounded px-3 py-1.5 ${tab === key ? "bg-blue-600/20 text-blue-400" : "text-[#8b98ad] hover:text-white"}`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "trades" &&
        (!trades ? (
          <Spinner />
        ) : trades.length === 0 ? (
          <Card><Empty message="No closed trades yet" /></Card>
        ) : (
          <Card title={`${trades.length} closed trades`}>
            <Table head={["Closed", "Symbol", "Entry", "Exit", "Qty", "Gross", "Fees", "Net P&L", "%", "Reason"]}>
              {trades.map((t) => (
                <tr key={t.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2 text-xs">{new Date(t.closed_at).toLocaleString()}</td>
                  <td className="px-3 py-2">{t.symbol}</td>
                  <td className="px-3 py-2">{fmtPrice(t.entry_price)}</td>
                  <td className="px-3 py-2">{fmtPrice(t.exit_price)}</td>
                  <td className="px-3 py-2">{t.quantity_base}</td>
                  <td className="px-3 py-2">${fmt(t.gross_pnl)}</td>
                  <td className="px-3 py-2">${fmt(t.fees)}</td>
                  <td className={`px-3 py-2 font-medium ${parseFloat(t.net_pnl) >= 0 ? "text-green-500" : "text-red-500"}`}>${fmt(t.net_pnl)}</td>
                  <td className={`px-3 py-2 ${parseFloat(t.pnl_pct) >= 0 ? "text-green-500" : "text-red-500"}`}>{fmt(t.pnl_pct)}%</td>
                  <td className="px-3 py-2"><Badge text={t.exit_reason} /></td>
                </tr>
              ))}
            </Table>
          </Card>
        ))}

      {tab === "orders" &&
        (!orders ? (
          <Spinner />
        ) : orders.length === 0 ? (
          <Card><Empty message="No orders yet" /></Card>
        ) : (
          <Card title={`${orders.length} orders`}>
            <Table head={["Created", "Symbol", "Side", "Type", "Status", "Qty", "Price", "Fee", "SL", "TP"]}>
              {orders.map((o) => (
                <tr key={o.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2 text-xs">{new Date(o.created_at).toLocaleString()}</td>
                  <td className="px-3 py-2">{o.symbol}</td>
                  <td className="px-3 py-2"><Badge text={o.side} /></td>
                  <td className="px-3 py-2">{o.order_type}</td>
                  <td className="px-3 py-2"><Badge text={o.status} /></td>
                  <td className="px-3 py-2">{o.quantity_base}</td>
                  <td className="px-3 py-2">{o.filled_price ? fmtPrice(o.filled_price) : o.requested_price ? fmtPrice(o.requested_price) : "-"}</td>
                  <td className="px-3 py-2">${fmt(o.fee)}</td>
                  <td className="px-3 py-2">{o.stop_loss ? fmtPrice(o.stop_loss) : "-"}</td>
                  <td className="px-3 py-2">{o.take_profit ? fmtPrice(o.take_profit) : "-"}</td>
                </tr>
              ))}
            </Table>
          </Card>
        ))}

      {tab === "recommendations" &&
        (!recs ? (
          <Spinner />
        ) : recs.length === 0 ? (
          <Card><Empty message="No recommendations stored yet" /></Card>
        ) : (
          <Card title={`${recs.length} recommendations (complete record including rejected)`}>
            <Table head={["Created", "Pair", "Action", "Status", "Conf", "Price", "Entry", "SL", "T1", "R/R", "Expires"]}>
              {recs.map((r) => (
                <tr key={r.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2 text-xs">{new Date(r.created_at).toLocaleString()}</td>
                  <td className="px-3 py-2">{r.pair_symbol}</td>
                  <td className="px-3 py-2"><Badge text={r.action} /></td>
                  <td className="px-3 py-2"><Badge text={r.status} /></td>
                  <td className="px-3 py-2">{fmt(r.confidence, 0)}</td>
                  <td className="px-3 py-2">{fmtPrice(r.current_price)}</td>
                  <td className="px-3 py-2">{r.entry_price ? fmtPrice(r.entry_price) : "-"}</td>
                  <td className="px-3 py-2">{r.stop_loss ? fmtPrice(r.stop_loss) : "-"}</td>
                  <td className="px-3 py-2">{r.target_1 ? fmtPrice(r.target_1) : "-"}</td>
                  <td className="px-3 py-2">{r.risk_reward_ratio ? fmt(r.risk_reward_ratio) : "-"}</td>
                  <td className="px-3 py-2 text-xs">{r.expires_at ? new Date(r.expires_at).toLocaleString() : "-"}</td>
                </tr>
              ))}
            </Table>
          </Card>
        ))}
    </div>
  );
}
