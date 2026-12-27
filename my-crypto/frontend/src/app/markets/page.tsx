"use client";

import { useMemo, useState } from "react";
import useSWR from "swr";
import Link from "next/link";
import { api } from "@/lib/api";
import { fmtInr, useUsdInr } from "@/lib/fx";
import { useLivePrices } from "@/lib/useLivePrices";
import { Badge, Card, Empty, Input, LivePriceBar, PageHeader, Select, Spinner, Table, fmt, fmtCompact, fmtPrice } from "@/components/ui";
import type { PairRow } from "@/lib/types";

export default function MarketsPage() {
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("volume");
  const [eligibleOnly, setEligibleOnly] = useState(true);
  const usdInr = useUsdInr();
  const { data, error, isLoading } = useSWR<PairRow[]>(
    `/api/v1/markets/pairs?eligible_only=${eligibleOnly}&sort=${sort}&limit=250`,
    api,
    { refreshInterval: 30000 }
  );

  const liveSymbols = (data ?? []).slice(0, 50).map((r) => r.symbol);
  const { tickers: live, status } = useLivePrices(liveSymbols);

  const filtered = useMemo(() => {
    if (!data) return [];
    const lowered = q.toLowerCase();
    return data.filter(
      (r) =>
        !q ||
        r.symbol.toLowerCase().includes(lowered) ||
        (r.coin?.name ?? "").toLowerCase().includes(lowered) ||
        (r.coin?.symbol ?? "").toLowerCase().includes(lowered)
    );
  }, [data, q]);

  return (
    <div>
      <PageHeader title="Markets" subtitle="All tracked spot pairs with live snapshot data" />
      <LivePriceBar />
      <Card
        title={`${filtered.length} pairs`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <span className="flex items-center gap-1.5 text-xs text-[#8b98ad]">
              <span className={`inline-block h-2 w-2 rounded-full ${status === "connected" ? "bg-green-500 animate-pulse" : status === "reconnecting" ? "bg-yellow-500" : "bg-red-500"}`} />
              {status === "connected" ? "live 1s" : status}
            </span>
            <Input placeholder="Search symbol or name…" value={q} onChange={(e) => setQ(e.target.value)} className="w-48" />
            <Select value={sort} onChange={(e) => setSort(e.target.value)} className="w-40">
              <option value="volume">Sort: Volume</option>
              <option value="rank">Sort: Market cap rank</option>
              <option value="change">Sort: 24h change</option>
              <option value="liquidity">Sort: Liquidity</option>
              <option value="symbol">Sort: Symbol</option>
            </Select>
            <label className="flex items-center gap-1 text-xs text-[#8b98ad]">
              <input type="checkbox" checked={eligibleOnly} onChange={(e) => setEligibleOnly(e.target.checked)} />
              Eligible only
            </label>
          </div>
        }
      >
        {isLoading ? (
          <Spinner />
        ) : filtered.length === 0 ? (
          <Empty message="No pairs yet — run a sync from the Market Scanner page" />
        ) : (
          <Table head={["Pair", "Name", "Rank", "Price (USD / INR)", "24h", "Volume", "Spread", "Liquidity", "Scan", ""]}>
            {filtered.slice(0, 150).map((r) => {
              const lt = live[r.symbol];
              const price = lt?.price ?? (r.price !== null ? parseFloat(r.price) : null);
              const change = lt?.changePct ?? (r.change_pct_24h !== null ? parseFloat(r.change_pct_24h) : null);
              return (
              <tr key={r.pair_id} className="border-b border-[#1a2231] hover:bg-[#171e2b]">
                <td className="px-3 py-2 font-medium">{r.symbol}</td>
                <td className="px-3 py-2 text-[#8b98ad]">{r.coin?.name ?? "-"}</td>
                <td className="px-3 py-2">{r.coin?.market_cap_rank ?? "-"}</td>
                <td className="px-3 py-2">
                  {price !== null ? fmtPrice(String(price)) : "-"}
                  {price !== null && (
                    <span className="ml-2 text-xs text-[#8b98ad]">{fmtInr(String(price), usdInr) || "₹…"}</span>
                  )}
                  {lt && <span className="ml-1.5 inline-block h-1.5 w-1.5 rounded-full bg-green-500 animate-pulse" title="live" />}
                </td>
                <td className={`px-3 py-2 ${change !== null && change >= 0 ? "text-green-500" : "text-red-500"}`}>
                  {change !== null ? `${fmt(String(change))}%` : "-"}
                </td>
                <td className="px-3 py-2">{fmtCompact(lt?.volumeQuote ?? r.volume_24h)}</td>
                <td className="px-3 py-2">{r.spread_bps !== null ? `${fmt(r.spread_bps, 1)} bps` : "-"}</td>
                <td className="px-3 py-2">{r.liquidity_score !== null ? fmt(r.liquidity_score, 0) : "-"}</td>
                <td className="px-3 py-2">
                  {r.scan ? (
                    <div className="flex items-center gap-1">
                      <Badge text={r.scan.trend} />
                      <span className="text-xs font-semibold">{fmt(r.scan.score, 0)}</span>
                    </div>
                  ) : (
                    <Badge text="unscanned" tone="gray" />
                  )}
                </td>
                <td className="px-3 py-2">
                  <Link href={`/coins/${encodeURIComponent(r.symbol)}`} className="text-xs text-blue-400">
                    details
                  </Link>
                </td>
              </tr>
              );
            })}
          </Table>
        )}
      </Card>
    </div>
  );
}
