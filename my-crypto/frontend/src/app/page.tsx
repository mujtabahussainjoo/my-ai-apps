"use client";

import useSWR from "swr";
import Link from "next/link";
import { api } from "@/lib/api";
import { fmtInr, useUsdInr } from "@/lib/fx";
import { Badge, Card, Empty, LivePriceBar, Money, PageHeader, Spinner, Stat, fmt, fmtCompact, fmtPrice } from "@/components/ui";
import type { Performance, Recommendation, ScanCandidate, Valuation } from "@/lib/types";

export default function OverviewPage() {
  const usdInr = useUsdInr();
  const { data: demoPerf, error: perfError } = useSWR<Performance>("/api/v1/performance/demo", api, { refreshInterval: 30000 });
  const { data: demoVal, error: valError } = useSWR<Valuation>("/api/v1/demo/portfolio", api, { refreshInterval: 30000 });
  const { data: recs } = useSWR<Recommendation[]>("/api/v1/recommendations?limit=5", api, { refreshInterval: 60000 });
  const { data: scan } = useSWR<ScanCandidate[]>("/api/v1/markets/scan/latest", api, { refreshInterval: 60000 });
  const { data: liveStatus } = useSWR<{ globally_enabled: boolean; account_trading_enabled: boolean }>("/api/v1/live/status", api, { refreshInterval: 60000 });

  if (perfError || valError) {
    return (
      <PageHeader title="Overview Dashboard" />
    );
  }

  return (
    <div>
      <PageHeader
        title="Overview Dashboard"
        subtitle="Demo account performance, latest AI recommendations and market scan"
        actions={
          <Link href="/scanner" className="rounded border border-[#232c3d] px-3 py-1.5 text-sm text-[#8b98ad] hover:text-white">
            Run scanner view
          </Link>
        }
      />

      <LivePriceBar />

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Portfolio value" value={<Money value={demoPerf?.total_value ?? 0} />} sub={`cash $${fmt(demoVal?.cash_balance ?? 0)}`} />
        <Stat
          label="Total P&L"
          value={<Money value={demoPerf?.total_pnl ?? 0} />}
          tone={parseFloat(demoPerf?.total_pnl ?? "0") >= 0 ? "green" : "red"}
          sub="since inception"
        />
        <Stat
          label="Unrealized P&L"
          value={<Money value={demoPerf?.unrealized_pnl ?? 0} />}
          tone={parseFloat(demoPerf?.unrealized_pnl ?? "0") >= 0 ? "green" : "red"}
          sub={`${demoPerf ? demoVal?.open_positions.length : 0} open positions`}
        />
        <Stat label="Win rate" value={`${fmt(demoPerf?.win_rate ?? 0, 1)}%`} sub={`${demoPerf?.trades_count ?? 0} closed trades`} />
        <Stat label="Max drawdown" value={`${fmt(demoPerf?.max_drawdown_pct ?? 0, 2)}%`} tone="red" />
        <Stat
          label="Live trading"
          value={
            <span className="flex items-center gap-1 text-base">
              <span className={`inline-block h-2 w-2 rounded-full ${liveStatus?.globally_enabled ? "bg-yellow-500" : "bg-gray-600"}`} />
              {liveStatus?.globally_enabled ? (liveStatus.account_trading_enabled ? "Armed" : "Ready") : "Disabled"}
            </span>
          }
          sub="safety first"
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          title="Latest AI recommendations"
          hint="The AI agents analyzed the market (technical indicators, chart patterns, sentiment) and produced these trading suggestions. BUY/STRONG_BUY cards can be executed on your demo account with one click — actual prices, stop-loss and targets are included."
          actions={<Link href="/recommendations" className="text-xs text-blue-400">View all</Link>}
        >
          {!recs ? (
            <Spinner />
          ) : recs.length === 0 ? (
            <Empty message="No recommendations yet — the agent cycle runs automatically" />
          ) : (
            <div className="space-y-2">
              {recs.map((rec) => (
                <div key={rec.id} className="flex items-center justify-between rounded border border-[#232c3d] px-3 py-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-medium">{rec.pair_symbol}</span>
                      <Badge text={rec.action} />
                      <Badge text={rec.status} />
                    </div>
                    <div className="mt-0.5 text-xs text-[#8b98ad]">
                      conf {fmt(rec.confidence, 0)} · {rec.timeframe} · {new Date(rec.created_at).toLocaleString()}
                    </div>
                  </div>
                  <div className="text-right text-sm">
                    <div>{fmtPrice(rec.current_price)}</div>
                    {rec.risk_reward_ratio && <div className="text-xs text-[#8b98ad]">R/R {fmt(rec.risk_reward_ratio)}</div>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card
          title="Top scanner candidates"
          hint="Every few minutes a market scanner ranks all tracked coins by recent activity — unusual volume, breakouts, trend strength and volatility. The top-ranked coins here are what the AI agents analyze in depth next."
          actions={<Link href="/scanner" className="text-xs text-blue-400">Open scanner</Link>}
        >
          {!scan ? (
            <Spinner />
          ) : scan.length === 0 ? (
            <Empty message="No scan results yet — run a market sync" />
          ) : (
            <div className="space-y-2">
              {scan.slice(0, 5).map((c) => (
                <div key={c.pair_id} className="flex items-center justify-between rounded border border-[#232c3d] px-3 py-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <Link href={`/coins/${encodeURIComponent(c.symbol)}`} className="font-medium hover:text-blue-400">
                        {c.symbol}
                      </Link>
                      <Badge text={c.trend} />
                      {c.unusual_volume && <Badge text="VOL SPIKE" tone="blue" />}
                    </div>
                    <div className="mt-0.5 text-xs text-[#8b98ad]">
                      {c.reasons.slice(0, 2).join(" · ") || "monitoring"}
                    </div>
                  </div>
                  <div className="text-right text-sm">
                    <div>${fmtPrice(c.price)}</div>
                    <div className="text-xs text-[#8b98ad]">
                      {fmtInr(c.price, usdInr) || "₹…"} · score {fmt(c.scan_score, 0)}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card title="Equity curve (demo)" hint="The total value of your demo account over time, snapshotted automatically every few minutes. A rising line means the AI's demo trades are making money overall." className="mt-4">
        <EquityPreview curve={demoPerf?.equity_curve ?? []} />
      </Card>
    </div>
  );
}

function EquityPreview({ curve }: { curve: { t: string; v: string }[] }) {
  if (curve.length < 2) return <Empty message="Equity curve builds as snapshots are recorded (every few minutes)" />;
  const values = curve.map((p) => parseFloat(p.v));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  return (
    <div className="flex h-32 items-end gap-px">
      {values.map((v, i) => (
        <div
          key={i}
          className="flex-1 rounded-t bg-blue-600/60"
          style={{ height: `${Math.max(2, ((v - min) / range) * 100)}%` }}
          title={`${curve[i].t}: $${fmt(v)}`}
        />
      ))}
    </div>
  );
}
