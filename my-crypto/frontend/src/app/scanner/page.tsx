"use client";

import { useState } from "react";
import useSWR from "swr";
import Link from "next/link";
import { api } from "@/lib/api";
import { Badge, Button, Card, Empty, PageHeader, Spinner, Table, fmt, fmtCompact, fmtPrice } from "@/components/ui";
import type { ScanCandidate } from "@/lib/types";

export default function ScannerPage() {
  const { data, error, mutate, isLoading } = useSWR<ScanCandidate[]>("/api/v1/markets/scan/latest", api, { refreshInterval: 30000 });
  const [syncing, setSyncing] = useState(false);
  const [syncMsg, setSyncMsg] = useState<string | null>(null);

  async function runSync() {
    setSyncing(true);
    setSyncMsg(null);
    try {
      const res = await api<{ mode: string; summary?: Record<string, unknown> }>("/api/v1/markets/sync", { method: "POST" });
      setSyncMsg(`Sync triggered (${res.mode}). Data refreshes shortly.`);
      setTimeout(() => mutate(), 8000);
    } catch (err) {
      setSyncMsg(err instanceof Error ? err.message : "Sync failed");
    } finally {
      setSyncing(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="AI Market Scanner"
        subtitle="Deterministic scan of eligible spot pairs: volume anomalies, volatility expansion, trend structure"
        actions={
          <>
            <Button onClick={runSync} disabled={syncing}>
              {syncing ? "Syncing…" : "Sync market data"}
            </Button>
            <Button variant="ghost" onClick={() => mutate()}>
              Refresh
            </Button>
          </>
        }
      />
      {syncMsg && <div className="mb-4 rounded border border-blue-500/30 bg-blue-500/10 px-3 py-2 text-sm text-blue-300">{syncMsg}</div>}
      {error && <div className="mb-4 rounded border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-400">Failed to load scan results</div>}

      <Card title="Top candidates (scan score)">
        {isLoading ? (
          <Spinner />
        ) : !data || data.length === 0 ? (
          <Empty message="No scan results yet. Click 'Sync market data' to fetch the universe, candles and run a scan." />
        ) : (
          <Table head={["Pair", "Price", "24h", "Volume 24h", "Liquidity", "Rel Vol", "RSI", "ADX", "ATR%", "Trend", "Score", "Signals"]}>
            {data.map((c) => (
              <tr key={c.pair_id} className="border-b border-[#1a2231] hover:bg-[#171e2b]">
                <td className="px-3 py-2">
                  <Link href={`/coins/${encodeURIComponent(c.symbol)}`} className="font-medium hover:text-blue-400">
                    {c.symbol}
                  </Link>
                </td>
                <td className="px-3 py-2">{fmtPrice(c.price)}</td>
                <td className={`px-3 py-2 ${parseFloat(c.change_pct_24h ?? "0") >= 0 ? "text-green-500" : "text-red-500"}`}>
                  {c.change_pct_24h !== null ? `${fmt(c.change_pct_24h)}%` : "-"}
                </td>
                <td className="px-3 py-2">{fmtCompact(c.volume_24h_usd)}</td>
                <td className="px-3 py-2">{fmt(c.liquidity_score, 0)}</td>
                <td className={`px-3 py-2 ${(c.rel_volume ?? 0) >= 1.5 ? "text-blue-400 font-medium" : ""}`}>{c.rel_volume !== null ? `${fmt(c.rel_volume)}x` : "-"}</td>
                <td className="px-3 py-2">{c.rsi_14 !== null ? fmt(c.rsi_14, 1) : "-"}</td>
                <td className="px-3 py-2">{c.adx_14 !== null ? fmt(c.adx_14, 1) : "-"}</td>
                <td className="px-3 py-2">{c.volatility_pct !== null ? `${fmt(c.volatility_pct)}%` : "-"}</td>
                <td className="px-3 py-2"><Badge text={c.trend} /></td>
                <td className="px-3 py-2 font-semibold">{fmt(c.scan_score, 1)}</td>
                <td className="px-3 py-2">
                  <div className="flex flex-wrap gap-1">
                    {c.breakout && <Badge text="BREAKOUT" tone="green" />}
                    {c.unusual_volume && <Badge text="VOL" tone="blue" />}
                    {c.volatility_expansion && <Badge text="VOLATILITY" tone="yellow" />}
                    {c.consolidation && <Badge text="SQUEEZE" tone="gray" />}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}
