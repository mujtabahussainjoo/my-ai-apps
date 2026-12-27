"use client";

import { useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Badge, Card, Empty, Money, PageHeader, Spinner, Stat, Table, fmt } from "@/components/ui";
import type { Performance } from "@/lib/types";

export default function PerformancePage() {
  const [accountType, setAccountType] = useState<"demo" | "live">("demo");
  const { data, error, isLoading } = useSWR<Performance>(`/api/v1/performance/${accountType}`, api, { refreshInterval: 60000 });

  return (
    <div>
      <PageHeader
        title="Performance Analytics"
        subtitle="Actual results separated by account — demo and live are never mixed"
        actions={
          <div className="flex gap-1 rounded border border-[#232c3d] p-1 text-sm">
            {(["demo", "live"] as const).map((t) => (
              <button
                key={t}
                onClick={() => setAccountType(t)}
                className={`rounded px-3 py-1.5 ${accountType === t ? "bg-blue-600/20 text-blue-400" : "text-[#8b98ad] hover:text-white"}`}
              >
                {t === "demo" ? "Demo account" : "Live account"}
              </button>
            ))}
          </div>
        }
      />
      {error && <div className="mb-4 rounded border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-400">Failed to load performance</div>}

      {isLoading ? (
        <Spinner />
      ) : !data ? (
        <Card><Empty message="No performance data yet" /></Card>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <Stat label="Total value" value={<Money value={data.total_value} />} />
            <Stat label="Total P&L" value={<Money value={data.total_pnl} />} tone={parseFloat(data.total_pnl) >= 0 ? "green" : "red"} />
            <Stat label="Realized P&L" value={<Money value={data.realized_pnl_total} />} />
            <Stat label="Unrealized P&L" value={<Money value={data.unrealized_pnl} />} tone={parseFloat(data.unrealized_pnl) >= 0 ? "green" : "red"} />
            <Stat label="Daily P&L" value={<Money value={data.daily_pnl} compact />} tone={parseFloat(data.daily_pnl) >= 0 ? "green" : "red"} />
            <Stat label="Weekly P&L" value={<Money value={data.weekly_pnl} compact />} tone={parseFloat(data.weekly_pnl) >= 0 ? "green" : "red"} />
            <Stat label="Monthly P&L" value={<Money value={data.monthly_pnl} compact />} tone={parseFloat(data.monthly_pnl) >= 0 ? "green" : "red"} />
            <Stat label="Win rate" value={`${fmt(data.win_rate, 1)}%`} sub={`${data.trades_count} trades`} />
            <Stat label="Profit factor" value={fmt(data.profit_factor)} />
            <Stat label="Max drawdown" value={`${fmt(data.max_drawdown_pct, 2)}%`} tone="red" />
            <Stat label="Sharpe / Sortino" value={`${fmt(data.sharpe_ratio)} / ${fmt(data.sortino_ratio)}`} />
            <Stat label="Avg R/R (executed)" value={data.avg_risk_reward ? fmt(data.avg_risk_reward) : "-"} />
          </div>

          <Card title="Portfolio equity curve">
            <EquityCurve curve={data.equity_curve} />
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Performance by cryptocurrency">
              {data.by_symbol.length === 0 ? (
                <Empty message="No closed trades yet" />
              ) : (
                <Table head={["Pair", "Trades", "Net P&L", "Win rate"]}>
                  {data.by_symbol.map((s) => (
                    <tr key={s.key} className="border-b border-[#1a2231]">
                      <td className="px-3 py-2">{s.key}</td>
                      <td className="px-3 py-2">{s.trades}</td>
                      <td className={`px-3 py-2 font-medium ${parseFloat(s.net_pnl) >= 0 ? "text-green-500" : "text-red-500"}`}><Money value={s.net_pnl} compact /></td>
                      <td className="px-3 py-2">{fmt(s.win_rate, 1)}%</td>
                    </tr>
                  ))}
                </Table>
              )}
            </Card>
            <Card title="Performance by exit reason">
              {data.by_exit_reason.length === 0 ? (
                <Empty message="No closed trades yet" />
              ) : (
                <Table head={["Exit reason", "Trades", "Net P&L", "Win rate"]}>
                  {data.by_exit_reason.map((s) => (
                    <tr key={s.key} className="border-b border-[#1a2231]">
                      <td className="px-3 py-2"><Badge text={s.key} /></td>
                      <td className="px-3 py-2">{s.trades}</td>
                      <td className={`px-3 py-2 font-medium ${parseFloat(s.net_pnl) >= 0 ? "text-green-500" : "text-red-500"}`}><Money value={s.net_pnl} compact /></td>
                      <td className="px-3 py-2">{fmt(s.win_rate, 1)}%</td>
                    </tr>
                  ))}
                </Table>
              )}
            </Card>
          </div>

          <Card
            title="Manual vs Agent trades"
            hint="Comparison of trades you took yourself versus trades the AI agent took automatically from its technical analysis. This tells you whether the AI adds value over your own decisions."
          >
            {!data.by_taken_by || data.by_taken_by.length === 0 ? (
              <Empty message="No closed trades yet" />
            ) : (
              <Table head={["Trade source", "Trades", "Net P&L", "Win rate"]}>
                {data.by_taken_by.map((s) => (
                  <tr key={s.key} className="border-b border-[#1a2231]">
                    <td className="px-3 py-2 font-medium">
                      {s.key === "agent" ? "🤖 Agent (AI analysis)" : "✍ Manual (you)"}
                    </td>
                    <td className="px-3 py-2">{s.trades}</td>
                    <td className={`px-3 py-2 font-medium ${parseFloat(s.net_pnl) >= 0 ? "text-green-500" : "text-red-500"}`}><Money value={s.net_pnl} compact /></td>
                    <td className="px-3 py-2">{fmt(s.win_rate, 1)}%</td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>

          <p className="text-xs text-[#5b687c]">
            Metrics reflect actual fills including fees and slippage. No profit projections are shown.
          </p>
        </div>
      )}
    </div>
  );
}

function EquityCurve({ curve }: { curve: { t: string; v: string }[] }) {
  if (curve.length < 2) return <Empty message="Equity curve builds as snapshots are recorded" />;
  const values = curve.map((p) => parseFloat(p.v));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  return (
    <div>
      <div className="flex h-48 items-end gap-px">
        {values.map((v, i) => (
          <div
            key={i}
            className={`flex-1 rounded-t ${v >= values[Math.max(0, i - 1)] ? "bg-green-600/60" : "bg-red-600/60"}`}
            style={{ height: `${Math.max(2, ((v - min) / range) * 100)}%` }}
            title={`${new Date(curve[i].t).toLocaleString()}: $${fmt(v)}`}
          />
        ))}
      </div>
      <div className="mt-1 flex justify-between text-xs text-[#8b98ad]">
        <span>{new Date(curve[0].t).toLocaleString()}</span>
        <span>{new Date(curve[curve.length - 1].t).toLocaleString()}</span>
      </div>
    </div>
  );
}
