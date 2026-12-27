"use client";

import { useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Badge, Button, Card, Empty, ErrorNote, PageHeader, Spinner, Stat, fmt, fmtPrice } from "@/components/ui";
import type { Recommendation } from "@/lib/types";

const ACTION_TONE: Record<string, "green" | "red" | "yellow" | "gray"> = {
  STRONG_BUY: "green",
  BUY: "green",
  WAIT: "yellow",
  HOLD: "yellow",
  AVOID: "red",
  EXIT: "red",
};

export default function RecommendationsPage() {
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [running, setRunning] = useState(false);
  const [runMsg, setRunMsg] = useState<string | null>(null);
  const [runErr, setRunErr] = useState<string | null>(null);
  const { data, error, mutate, isLoading } = useSWR<Recommendation[]>(
    `/api/v1/recommendations?limit=100${statusFilter ? `&status=${statusFilter}` : ""}`,
    api,
    { refreshInterval: 30000 }
  );

  async function runNow() {
    setRunning(true);
    setRunErr(null);
    setRunMsg(null);
    try {
      const res = await api<{ status: string; message?: string; steps?: Record<string, unknown> }>("/api/v1/agents/run-now", { method: "POST" });
      setRunMsg(
        res.message ??
          `AI finished: ${String(res.steps?.decisions ?? 0)} decisions, ${String(res.steps?.auto_executed_count ?? 0)} demo trades executed.`
      );
      setTimeout(() => mutate(), 15000);
    } catch (e) {
      setRunErr(e instanceof Error ? e.message : "Analysis run failed");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="AI Trade Recommendations"
        subtitle="What the AI decided and why — every recommendation is stored, including rejected signals"
        actions={
          <div className="flex items-center gap-2">
            <Button onClick={runNow} disabled={running}>
              {running ? "Agents working…" : "Run AI analysis now"}
            </Button>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded border border-[#232c3d] bg-[#171e2b] px-2 py-1.5 text-sm"
            >
              <option value="">All statuses</option>
              <option value="active">Active</option>
              <option value="executed">Executed</option>
              <option value="rejected">Rejected</option>
              <option value="expired">Expired</option>
            </select>
          </div>
        }
      />
      <ErrorNote message={runErr} />
      {runMsg && <div className="mb-4 rounded border border-green-500/30 bg-green-500/10 px-3 py-2 text-sm text-green-400">{runMsg}</div>}
      {error && <div className="mb-4 rounded border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-400">Failed to load recommendations</div>}

      {isLoading ? (
        <Spinner />
      ) : !data || data.length === 0 ? (
        <Card>
          <Empty message="No recommendations yet." />
          <p className="text-center text-sm text-[#8b98ad]">
            The AI needs market data first. Click <strong>Run AI analysis now</strong> above — it will fetch live prices, run the technical analysis agents, and take any qualifying demo trades automatically.
          </p>
          {running && <Spinner />}
        </Card>
      ) : (
        <div className="space-y-4">
          {data.map((rec) => (
            <RecommendationCard key={rec.id} rec={rec} onChanged={() => mutate()} />
          ))}
        </div>
      )}
    </div>
  );
}

function RecommendationCard({ rec, onChanged }: { rec: Recommendation; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const actionable = rec.action === "STRONG_BUY" || rec.action === "BUY";
  const executable = actionable && rec.status === "active";

  async function execute() {
    setBusy(true);
    setMsg(null);
    try {
      await api("/api/v1/demo/execute-recommendation", {
        method: "POST",
        body: JSON.stringify({ recommendation_id: rec.id }),
      });
      setMsg("Executed on the demo account. View it in the Demo Terminal.");
      onChanged();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Execution failed");
    } finally {
      setBusy(false);
    }
  }

  const scores = (rec.scores?.domain ?? {}) as Record<string, number>;

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-lg font-semibold">{rec.pair_symbol}</span>
            <span className="text-sm text-[#8b98ad]">{rec.crypto_name}</span>
            <Badge text={rec.action} tone={ACTION_TONE[rec.action]} />
            <Badge text={rec.status} />
            <span className="text-xs text-[#8b98ad]">{rec.timeframe} · conf {fmt(rec.confidence, 0)}/100</span>
          </div>
          <div className="mt-1 text-xs text-[#8b98ad]">
            {new Date(rec.created_at).toLocaleString()} · expires {rec.expires_at ? new Date(rec.expires_at).toLocaleString() : "-"}
          </div>
        </div>
        <div className="text-right">
          <div className="text-lg font-semibold">{fmtPrice(rec.current_price)}</div>
          <div className="text-xs text-[#8b98ad]">current market price</div>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
        <Stat label="Entry" value={fmtPrice(rec.entry_price)} />
        <Stat label="Stop loss" value={fmtPrice(rec.stop_loss)} tone="red" />
        <Stat label="Target 1" value={fmtPrice(rec.target_1)} tone="green" />
        <Stat label="Target 2" value={fmtPrice(rec.target_2)} tone="green" />
        <Stat label="Risk/Reward" value={rec.risk_reward_ratio ? fmt(rec.risk_reward_ratio) : "-"} />
        <Stat label="Position size" value={rec.position_size_quote ? `$${fmt(rec.position_size_quote)}` : "-"} />
        <Stat label="Holding period" value={<span className="text-sm">{rec.expected_holding_period ?? "-"}</span>} />
      </div>

      {rec.action !== "STRONG_BUY" && rec.action !== "BUY" && (
        <div className="mt-2 rounded border border-blue-500/20 bg-blue-500/5 px-3 py-2 text-xs text-blue-300">
          {rec.action === "WAIT"
            ? "Hypothetical watch plan — what the AI would do if this signal upgraded to BUY. No trade is placed while the signal is WAIT."
            : "Hypothetical plan — what the AI would have done. This signal was rejected, so no trade is placed."}
        </div>
      )}

      {Object.keys(scores).length > 0 && (
        <div className="mt-4 grid grid-cols-5 gap-2">
          {Object.entries(scores).map(([domain, score]) => (
            <div key={domain} className="rounded border border-[#232c3d] p-2 text-center">
              <div className="text-[10px] uppercase text-[#8b98ad]">{domain}</div>
              <div className={`text-sm font-semibold ${score >= 60 ? "text-green-500" : score <= 40 ? "text-red-500" : "text-yellow-500"}`}>
                {fmt(score, 0)}
              </div>
            </div>
          ))}
        </div>
      )}

      {msg && <div className="mt-3 rounded border border-blue-500/30 bg-blue-500/10 px-3 py-2 text-sm text-blue-300">{msg}</div>}

      <div className="mt-4 flex items-center gap-2">
        {executable && (
          <Button onClick={execute} disabled={busy}>
            {busy ? "Executing…" : "Execute on demo account"}
          </Button>
        )}
        <Button variant="ghost" onClick={() => setOpen(!open)}>
          {open ? "Hide evidence" : "Show evidence & explanations"}
        </Button>
      </div>

      {open && (
        <div className="mt-4 space-y-3 text-sm">
          <Explanation title="Technical analysis" text={rec.technical_explanation} />
          <Explanation title="Fundamental analysis" text={rec.fundamental_explanation} />
          <Explanation title="Chart pattern" text={rec.chart_explanation} />
          <Explanation title="Sentiment" text={rec.sentiment_explanation} />
          <Explanation title="Risk assessment" text={rec.risk_assessment} />
          {rec.invalidation_conditions && rec.invalidation_conditions.length > 0 && (
            <div className="rounded border border-yellow-500/20 bg-yellow-500/5 p-3">
              <div className="mb-1 text-xs font-semibold uppercase text-yellow-500">Invalidation conditions</div>
              <ul className="list-disc pl-5 text-xs text-[#8b98ad]">
                {rec.invalidation_conditions.map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
            </div>
          )}
          {rec.data_sources && (
            <div className="text-xs text-[#8b98ad]">
              Data sources: {rec.data_sources.map((s) => s.provider).join(", ")}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

function Explanation({ title, text }: { title: string; text?: string | null }) {
  if (!text) return null;
  return (
    <div className="rounded border border-[#232c3d] bg-[#0d1219] p-3">
      <div className="mb-1 text-xs font-semibold uppercase text-[#8b98ad]">{title}</div>
      <p className="whitespace-pre-wrap leading-relaxed">{text}</p>
    </div>
  );
}
