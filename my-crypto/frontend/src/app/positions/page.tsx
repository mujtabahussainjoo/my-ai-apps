"use client";

import useSWR from "swr";
import { api } from "@/lib/api";
import { Card, Empty, Money, PageHeader, Spinner, Table, fmt, fmtPrice } from "@/components/ui";
import type { Position } from "@/lib/types";

export default function PositionsPage() {
  const { data: open, isLoading } = useSWR<Position[]>("/api/v1/demo/positions?open_only=true", api, { refreshInterval: 15000 });
  const { data: closed } = useSWR<Position[]>("/api/v1/demo/positions?open_only=false", api);

  return (
    <div>
      <PageHeader title="Open Positions" subtitle="Demo account spot positions with attached stop-loss and take-profit levels" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={`Open positions (${open?.length ?? 0})`}>
          {isLoading ? (
            <Spinner />
          ) : !open || open.length === 0 ? (
            <Empty message="No open positions" />
          ) : (
            <Table head={["Symbol", "Qty", "Avg entry", "Mark", "Value", "Unrl P&L", "Stop loss", "Take profit", "Realized", "Opened"]}>
              {open.map((p) => {
                const unrl = p.unrealized_pnl !== null ? parseFloat(p.unrealized_pnl) : null;
                return (
                <tr key={p.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2 font-medium">{p.symbol}</td>
                  <td className="px-3 py-2">{p.quantity_base}</td>
                  <td className="px-3 py-2">{fmtPrice(p.avg_entry_price)}</td>
                  <td className="px-3 py-2">{p.mark_price ? fmtPrice(p.mark_price) : "-"}</td>
                  <td className="px-3 py-2">{p.value ? <Money value={p.value} compact /> : "-"}</td>
                  <td className={`px-3 py-2 font-medium ${unrl !== null && unrl >= 0 ? "text-green-500" : "text-red-500"}`}>
                    {unrl !== null ? <Money value={unrl} compact /> : "-"}
                  </td>
                  <td className="px-3 py-2 text-red-400">{p.stop_loss ? fmtPrice(p.stop_loss) : "-"}</td>
                  <td className="px-3 py-2 text-green-500">{p.take_profit ? fmtPrice(p.take_profit) : "-"}</td>
                  <td className="px-3 py-2"><Money value={p.realized_pnl} compact /></td>
                  <td className="px-3 py-2 text-xs">{new Date(p.opened_at).toLocaleString()}</td>
                </tr>
                );
              })}
            </Table>
          )}
        </Card>
        <Card title="Recently closed positions">
          {!closed ? (
            <Spinner />
          ) : closed.length === 0 ? (
            <Empty message="Nothing closed yet" />
          ) : (
            <Table head={["Symbol", "Qty", "Entry", "Closed", "Realized P&L"]}>
              {closed.slice(0, 25).map((p) => (
                <tr key={p.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2">{p.symbol}</td>
                  <td className="px-3 py-2">{p.quantity_base}</td>
                  <td className="px-3 py-2">{fmtPrice(p.avg_entry_price)}</td>
                  <td className="px-3 py-2 text-xs">{p.closed_at ? new Date(p.closed_at).toLocaleString() : "-"}</td>
                  <td className={`px-3 py-2 font-medium ${parseFloat(p.realized_pnl) >= 0 ? "text-green-500" : "text-red-500"}`}>
                    <Money value={p.realized_pnl} compact />
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </div>
  );
}
