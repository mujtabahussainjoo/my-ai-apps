"use client";

import { use, useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import Link from "next/link";
import { api } from "@/lib/api";
import { Badge, Button, Card, Empty, ErrorNote, Input, PageHeader, Select, Spinner, Stat, Table, fmt, fmtCompact, fmtPrice } from "@/components/ui";
import PriceChart from "@/components/PriceChart";
import type { Candle, PairDetail, PairRow } from "@/lib/types";

const TIMEFRAMES = ["15m", "1h", "4h", "1d"];

export default function CoinDetailsPage({ params }: { params: Promise<{ symbol: string }> }) {
  const { symbol } = use(params);
  const decoded = decodeURIComponent(symbol);
  const { data: pairs } = useSWR<PairRow[]>("/api/v1/markets/pairs?eligible_only=false&limit=250", api);
  const pair = useMemo(() => pairs?.find((p) => p.symbol.toUpperCase() === decoded.toUpperCase()), [pairs, decoded]);
  const [timeframe, setTimeframe] = useState("4h");
  const [tab, setTab] = useState<"chart" | "technical" | "fundamental">("chart");
  const [buyAmount, setBuyAmount] = useState("500");
  const [orderMsg, setOrderMsg] = useState<string | null>(null);
  const [orderErr, setOrderErr] = useState<string | null>(null);

  const { data: candles } = useSWR<Candle[]>(
    pair ? `/api/v1/markets/pairs/${pair.pair_id}/candles?timeframe=${timeframe}&limit=300` : null,
    api,
    { refreshInterval: 60000 }
  );
  const { data: detail } = useSWR<PairDetail>(pair ? `/api/v1/markets/pairs/${pair.pair_id}` : null, api);
  const { data: technical } = useSWR<{ timeframes: Record<string, { status: string; analysis: Record<string, unknown> }>; trend_alignment?: Record<string, number> }>(
    pair ? `/api/v1/markets/pairs/${pair.pair_id}/technical` : null,
    api
  );
  const { data: fundamentals, error: faError } = useSWR<{ status: string; [k: string]: unknown }>(
    pair ? `/api/v1/markets/pairs/${pair.pair_id}/fundamentals` : null,
    api,
    { revalidateOnFocus: false }
  );

  async function placeMarketBuy() {
    if (!pair) return;
    setOrderErr(null);
    setOrderMsg(null);
    try {
      const order = await api<{ status: string; filled_price: string; fee: string }>("/api/v1/demo/orders", {
        method: "POST",
        body: JSON.stringify({
          pair_id: pair.pair_id,
          side: "buy",
          order_type: "market",
          quote_amount: buyAmount,
        }),
      });
      setOrderMsg(`Filled ${order.status} @ ${fmtPrice(order.filled_price)} (fee ${order.fee})`);
    } catch (err) {
      setOrderErr(err instanceof Error ? err.message : "Order failed");
    }
  }

  if (!pairs) return <Spinner />;
  if (!pair)
    return (
      <div>
        <PageHeader title={decoded} />
        <Card>
          <Empty message={`No tracked pair found for "${decoded}". Sync market data from the Scanner first.`} />
          <div className="mt-3">
            <Link href="/scanner" className="text-sm text-blue-400">Go to scanner →</Link>
          </div>
        </Card>
      </div>
    );

  const scan = pair.scan;
  const indicators = detail?.indicators_by_timeframe?.[timeframe];
  const ta = technical?.timeframes?.[timeframe]?.analysis ?? {};

  return (
    <div>
      <PageHeader
        title={pair.symbol}
        subtitle={`${pair.coin?.name ?? ""} ${pair.coin?.market_cap_rank ? `· rank #${pair.coin.market_cap_rank}` : ""} · ${pair.exchange_id} spot`}
        actions={
          <div className="flex items-center gap-2">
            {scan && (
              <>
                <Badge text={scan.trend} />
                <Badge text={`scan ${fmt(scan.score, 0)}`} tone="blue" />
              </>
            )}
          </div>
        }
      />

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        <Stat label="Price" value={`$${fmtPrice(pair.price)}`} />
        <Stat
          label="24h change"
          value={`${pair.change_pct_24h !== null ? fmt(pair.change_pct_24h) : "-"}%`}
          tone={parseFloat(pair.change_pct_24h ?? "0") >= 0 ? "green" : "red"}
        />
        <Stat label="24h volume" value={fmtCompact(pair.volume_24h)} />
        <Stat label="Spread" value={pair.spread_bps !== null ? `${fmt(pair.spread_bps, 1)} bps` : "-"} />
        <Stat label="Liquidity score" value={pair.liquidity_score !== null ? fmt(pair.liquidity_score, 0) : "-"} />
        <Stat label="RSI (14)" value={ta.rsi_14 ? fmt(ta.rsi_14 as number, 1) : "-"} />
      </div>

      <div className="mb-4 flex gap-1 rounded border border-[#232c3d] p-1 text-sm w-fit">
        {(
          [
            ["chart", "Chart"],
            ["technical", "Technical Analysis"],
            ["fundamental", "Fundamental Analysis"],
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

      {tab === "chart" && (
        <div className="space-y-4">
          <Card title="Price chart" actions={
            <Select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} className="w-24">
              {TIMEFRAMES.map((tf) => <option key={tf} value={tf}>{tf}</option>)}
            </Select>
          }>
            {candles && candles.length > 0 ? <PriceChart candles={candles} height={440} /> : <Empty message="No candles stored for this timeframe" />}
          </Card>
          <Card title="Quick demo trade">
            <div className="flex flex-wrap items-end gap-2">
              <div>
                <label className="mb-1 block text-xs text-[#8b98ad]">Amount (USDT)</label>
                <Input value={buyAmount} onChange={(e) => setBuyAmount(e.target.value)} className="w-32" />
              </div>
              <Button onClick={placeMarketBuy}>Market buy (demo)</Button>
              <Link href="/demo" className="text-xs text-blue-400">Demo terminal →</Link>
            </div>
            {orderMsg && <div className="mt-2 rounded border border-green-500/30 bg-green-500/10 px-3 py-2 text-sm text-green-400">{orderMsg}</div>}
            <div className="mt-2"><ErrorNote message={orderErr} /></div>
          </Card>
        </div>
      )}

      {tab === "technical" && (
        <div className="space-y-4">
          <Card title={`Technical analysis · ${timeframe}`} actions={
            <Select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} className="w-24">
              {TIMEFRAMES.map((tf) => <option key={tf} value={tf}>{tf}</option>)}
            </Select>
          }>
            {technical ? (
              <div className="grid gap-4 md:grid-cols-2">
                <div>
                  <h4 className="mb-2 text-xs font-semibold uppercase text-[#8b98ad]">Indicator snapshot</h4>
                  <Table head={["Indicator", "Value"]}>
                    {[
                      ["RSI 14", ta.rsi_14],
                      ["ADX 14", ta.adx_14],
                      ["ATR %", ta.atr_pct],
                      ["MACD hist", ta.macd_hist],
                      ["Rel volume", ta.rel_volume ? `${fmt(ta.rel_volume as number)}x` : null],
                      ["BB position", ta.bb_position],
                      ["Support", ta.support],
                      ["Resistance", ta.resistance],
                    ].map(([label, value]) => (
                      <tr key={String(label)} className="border-b border-[#1a2231]">
                        <td className="px-3 py-1.5 text-[#8b98ad]">{String(label)}</td>
                        <td className="px-3 py-1.5">{value !== null && value !== undefined ? fmt(value as number) : "-"}</td>
                      </tr>
                    ))}
                  </Table>
                  <div className="mt-3 flex flex-wrap gap-1">
                    {Object.entries({
                      "EMA stack bullish": ta.ema_stack_bullish,
                      "EMA stack bearish": ta.ema_stack_bearish,
                      "EMA 9/21 cross up": ta.ema_cross_up,
                      "MACD cross up": ta.macd_cross_up,
                      "Breakout": ta.breakout,
                      "Breakdown": ta.breakdown,
                      Consolidation: ta.consolidation,
                      "Volume confirmed": ta.volume_confirmed,
                      Overbought: ta.overbought,
                      Oversold: ta.oversold,
                      "Higher highs": ta.higher_highs,
                      "Higher lows": ta.higher_lows,
                    }).map(([label, value]) =>
                      value ? <Badge key={label} text={label} tone={/bearish|Breakdown|Oversold|Overbought/.test(label) ? "red" : "green"} /> : null
                    )}
                  </div>
                </div>
                <div>
                  <h4 className="mb-2 text-xs font-semibold uppercase text-[#8b98ad]">Multi-timeframe alignment</h4>
                  {technical.trend_alignment && (
                    <div className="grid grid-cols-3 gap-2 text-center">
                      <div className="rounded border border-green-500/30 bg-green-500/5 p-3">
                        <div className="text-lg font-semibold text-green-500">{technical.trend_alignment.uptrend_count ?? 0}</div>
                        <div className="text-xs text-[#8b98ad]">uptrend TFs</div>
                      </div>
                      <div className="rounded border border-yellow-500/30 bg-yellow-500/5 p-3">
                        <div className="text-lg font-semibold text-yellow-500">{technical.trend_alignment.range_count ?? 0}</div>
                        <div className="text-xs text-[#8b98ad]">range TFs</div>
                      </div>
                      <div className="rounded border border-red-500/30 bg-red-500/5 p-3">
                        <div className="text-lg font-semibold text-red-500">{technical.trend_alignment.downtrend_count ?? 0}</div>
                        <div className="text-xs text-[#8b98ad]">downtrend TFs</div>
                      </div>
                    </div>
                  )}
                  <div className="mt-3 space-y-1 text-xs text-[#8b98ad]">
                    {(ta.notes as string[] | undefined)?.map((note, i) => (
                      <div key={i}>• {note}</div>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <Spinner />
            )}
          </Card>
          {indicators && (
            <Card title="Stored indicator values (agent-computed)">
              <Table head={["", "EMA9", "EMA21", "EMA50", "EMA200", "SMA50", "SMA200", "VWAP", "BB mid", "ATR"]}>
                <tr className="border-b border-[#1a2231]">
                  {["", indicators.ema_9, indicators.ema_21, indicators.ema_50, indicators.ema_200, indicators.sma_50, indicators.sma_200, indicators.vwap, indicators.bb_middle, indicators.atr_14].map((v, i) => (
                    <td key={i} className="px-3 py-1.5">{i === 0 ? timeframe : fmtPrice(v as string)}</td>
                  ))}
                </tr>
              </Table>
            </Card>
          )}
        </div>
      )}

      {tab === "fundamental" && (
        <Card title="Fundamental analysis">
          {faError ? (
            <ErrorNote message="Failed to load fundamentals" />
          ) : !fundamentals ? (
            <Spinner />
          ) : fundamentals.status === "no_data" ? (
            <Empty message="No fundamental data fetched yet for this asset ( CoinGecko lookup may have failed or the asset is not mapped)." />
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              <Table head={["Metric", "Value"]}>
                {[
                  ["Market cap", fmtCompact(fundamentals.market_cap as string)],
                  ["Market cap rank", fundamentals.market_cap_rank ? `#${fundamentals.market_cap_rank}` : "-"],
                  ["Fully diluted valuation", fmtCompact(fundamentals.fully_diluted_valuation as string)],
                  ["FDV / Market cap", fundamentals.fdv_to_mcap ? fmt(fundamentals.fdv_to_mcap as number) : "-"],
                  ["Circulating supply", fmtCompact(fundamentals.circulating_supply as string)],
                  ["Total supply", fmtCompact(fundamentals.total_supply as string)],
                  ["Max supply", fmtCompact(fundamentals.max_supply as string)],
                  ["Supply gap (unlocks)", fundamentals.supply_gap_pct !== null && fundamentals.supply_gap_pct !== undefined ? `${fmt(fundamentals.supply_gap_pct as number)}%` : "-"],
                  ["Unlock pressure", fundamentals.unlock_pressure ? String(fundamentals.unlock_pressure) : "-"],
                  ["TVL (DeFiLlama)", fundamentals.tvl ? fmtCompact(fundamentals.tvl as string) : "n/a"],
                  ["TVL / Market cap", fundamentals.tvl_to_mcap ? fmt(fundamentals.tvl_to_mcap as number) : "-"],
                  ["GitHub commits (4w)", String(fundamentals.github_commits_30d ?? "-")],
                ].map(([label, value]) => (
                  <tr key={String(label)} className="border-b border-[#1a2231]">
                    <td className="px-3 py-1.5 text-[#8b98ad]">{label}</td>
                    <td className="px-3 py-1.5">{String(value ?? "-")}</td>
                  </tr>
                ))}
              </Table>
              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase text-[#8b98ad]">Data provenance</h4>
                <div className="space-y-2 text-xs text-[#8b98ad]">
                  {((fundamentals.sources as { provider: string; fetched_at?: string; url?: string }[]) ?? []).map((s, i) => (
                    <div key={i} className="rounded border border-[#232c3d] p-2">
                      <div className="font-medium text-[#e2e8f0]">{s.provider}</div>
                      {s.fetched_at && <div>fetched {new Date(s.fetched_at).toLocaleString()}</div>}
                      {s.url && <a href={s.url} target="_blank" rel="noreferrer" className="text-blue-400">{s.url}</a>}
                    </div>
                  ))}
                </div>
                <p className="mt-3 text-xs text-[#5b687c]">
                  Every metric is timestamped and sourced. Missing data is never fabricated.
                </p>
              </div>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
