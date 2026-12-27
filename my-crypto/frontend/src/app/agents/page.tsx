"use client";

import { useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Badge, Button, Card, Empty, ErrorNote, Hint, PageHeader, Spinner, Table, fmt } from "@/components/ui";
import type { AgentRun, AgentRunDetail } from "@/lib/types";

const AGENT_INFO: Record<string, { label: string; hint: string }> = {
  technical: {
    label: "Technical Analysis",
    hint: "Reads the price chart: trend (EMA/MACD/ADX), momentum (RSI/Stochastic), volatility (ATR/Bollinger) and volume. This is the core TA agent.",
  },
  fundamental: {
    label: "Fundamentals",
    hint: "Looks at the coin's basics — market cap rank, TVL/protocol data — to judge whether the project is solid.",
  },
  chart: {
    label: "Chart Structure",
    hint: "Detects chart patterns: support/resistance levels, breakouts, and whether the overall structure is bullish or bearish.",
  },
  sentiment: {
    label: "Sentiment",
    hint: "Measures market mood — Fear & Greed index and news headlines — to spot crowd extremes (extreme fear can be a buying signal).",
  },
  risk: {
    label: "Risk Management",
    hint: "Sizes the position and sets stop-loss/take-profit before anything is traded. Rejects trades that break risk limits.",
  },
  validation: {
    label: "Validation",
    hint: "Final safety check — blocks trades with contradictory evidence, stale data or weak confidence.",
  },
  scanner: {
    label: "Market Scanner",
    hint: "Ranks all tracked coins by activity (volume spikes, breakouts, trend strength) and picks the top candidates to analyze.",
  },
  llm: {
    label: "AI Interpretation",
    hint: "Optional language-model review. It can only veto a trade, never invent numbers or approve a risky one.",
  },
};

type RunNowResult = {
  status: string;
  steps?: Record<string, unknown>;
  decisions?: { pair: string; action: string; confidence: string | number; notes?: string[] }[];
  auto_executed?: { symbol: string; action: string; status: string; filled_price: string | null; quantity_base: string | null; error: string | null }[];
  errors?: string[];
};

export default function AgentsPage() {
  const { data: runs, isLoading, mutate: mutateRuns } = useSWR<AgentRun[]>("/api/v1/agents/runs?limit=30", api, { refreshInterval: 30000 });
  const [runId, setRunId] = useState<string | null>(null);
  const { data: detail } = useSWR<AgentRunDetail>(runId ? `/api/v1/agents/runs/${runId}` : null, api);

  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [runResult, setRunResult] = useState<RunNowResult | null>(null);

  async function runNow() {
    setRunning(true);
    setRunError(null);
    setRunResult(null);
    try {
      const result = await api<{ status: string; task_id?: string; message?: string }>("/api/v1/agents/run-now", { method: "POST" });
      if (result.status === "dispatched") {
        setRunResult({ status: "dispatched", errors: [result.message ?? "AI pipeline started — results appear below in a couple of minutes."] });
      } else {
        setRunResult(result as RunNowResult);
      }
      mutateRuns();
    } catch (e) {
      setRunError(e instanceof Error ? e.message : "Analysis run failed");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="AI Agent Activity"
        subtitle="The AI analyzes the market, makes a decision, and takes demo trades automatically — you watch the results here"
        actions={
          <Button onClick={runNow} disabled={running}>
            {running ? "Agents working…" : "Run AI analysis now"}
          </Button>
        }
      />
      <ErrorNote message={runError} />

      {runResult && (
        <Card
          title={runResult.status === "dispatched" ? "AI pipeline started" : "Latest run result"}
          hint="This is what the AI does: scanned candidates, analyzed each one, made a decision, and automatically executed qualifying BUY signals on your demo account."
          className="mb-4"
        >
          <div className="space-y-3">
            {runResult.status === "dispatched" ? (
              <div className="rounded border border-blue-500/30 bg-blue-500/10 p-3 text-sm text-blue-300">
                {runResult.errors?.[0] ?? "AI pipeline started — results appear below in a couple of minutes."}
              </div>
            ) : (
              <>
            <div className="flex flex-wrap gap-2 text-xs text-[#8b98ad]">
              <span>Candidates: {String(runResult.steps?.candidates ?? "-")}</span>
              <span>·</span>
              <span>Decisions: {String(runResult.steps?.decisions ?? "-")}</span>
              <span>·</span>
              <span>Demo trades executed: {String(runResult.steps?.auto_executed_count ?? 0)}</span>
            </div>
            {(runResult.decisions ?? []).length > 0 && (
              <Table head={["Coin", "Decision", "Confidence"]}>
                {runResult.decisions!.map((d, i) => (
                  <tr key={i} className="border-b border-[#1a2231]">
                    <td className="px-3 py-1.5">{d.pair}</td>
                    <td className="px-3 py-1.5"><Badge text={d.action} /></td>
                    <td className="px-3 py-1.5">{fmt(d.confidence, 0)}/100</td>
                  </tr>
                ))}
              </Table>
            )}
            {(runResult.auto_executed ?? []).length > 0 && (
              <Table head={["Coin", "Action", "Status", "Fill price", "Qty", "Note"]}>
                {runResult.auto_executed!.map((e, i) => (
                  <tr key={i} className="border-b border-[#1a2231]">
                    <td className="px-3 py-1.5">{e.symbol}</td>
                    <td className="px-3 py-1.5"><Badge text={e.action} /></td>
                    <td className="px-3 py-1.5"><Badge text={e.status} /></td>
                    <td className="px-3 py-1.5">{e.filled_price ?? "-"}</td>
                    <td className="px-3 py-1.5">{e.quantity_base ?? "-"}</td>
                    <td className="px-3 py-1.5 text-xs text-[#8b98ad]">{e.error ?? ""}</td>
                  </tr>
                ))}
              </Table>
            )}
            {(runResult.errors ?? []).length > 0 && (
              <div className="rounded border border-yellow-500/30 bg-yellow-500/5 p-2 text-xs text-yellow-500">
                {runResult.errors!.join("; ")}
              </div>
            )}
              </>
            )}
          </div>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          title="Recent runs"
          hint="Each row is one full AI cycle: the scanner picked candidates, specialist agents analyzed them, and decisions were recorded. Click details to see each agent's verdict."
        >
          {isLoading ? (
            <Spinner />
          ) : !runs || runs.length === 0 ? (
            <Empty message="No runs yet — click “Run AI analysis now” above" />
          ) : (
            <Table head={["Started", "Trigger", "Status", "Decisions", ""]}>
              {runs.map((r) => {
                const decisions = (r.summary?.decisions as { pair: string; action: string }[] | undefined) ?? [];
                return (
                  <tr key={r.id} className="border-b border-[#1a2231]">
                    <td className="px-3 py-2 text-xs">{new Date(r.started_at).toLocaleString()}</td>
                    <td className="px-3 py-2">{r.trigger === "schedule" ? "automatic" : r.trigger}</td>
                    <td className="px-3 py-2"><Badge text={r.status} /></td>
                    <td className="px-3 py-2 text-xs">
                      {decisions.slice(0, 3).map((d) => (
                        <div key={d.pair}>
                          {d.pair}: <Badge text={d.action} />
                        </div>
                      ))}
                      {decisions.length > 3 && <div className="text-[#8b98ad]">+{decisions.length - 3} more</div>}
                    </td>
                    <td className="px-3 py-2">
                      <button className="text-xs text-blue-400" onClick={() => setRunId(r.id)}>
                        details
                      </button>
                    </td>
                  </tr>
                );
              })}
            </Table>
          )}
        </Card>

        <Card
          title="Run detail"
          hint="Hover an agent name to see exactly what it does. Verdicts feed the final decision; executed demo trades from this run are shown at the bottom."
        >
          {!detail ? (
            <Empty message="Select a run to inspect individual agent verdicts" />
          ) : (
            <div>
              <div className="mb-3 text-xs text-[#8b98ad]">
                Run {detail.id.slice(0, 8)} · started {new Date(detail.started_at).toLocaleString()}
                {detail.finished_at && ` · finished ${new Date(detail.finished_at).toLocaleTimeString()}`}
              </div>
              {detail.error && <div className="mb-3 rounded border border-red-500/30 bg-red-500/10 p-2 text-xs text-red-400">{detail.error}</div>}
              <Table head={["Agent", "Verdict", "Score", "Summary"]}>
                {detail.analyses.map((a, i) => {
                  const info = AGENT_INFO[a.agent_name];
                  return (
                    <tr key={i} className="border-b border-[#1a2231]">
                      <td className="px-3 py-2">
                        <span className="inline-flex items-center gap-1.5">
                          <span className="font-medium">{info?.label ?? a.agent_name}</span>
                          {info && <Hint text={info.hint} />}
                        </span>
                      </td>
                      <td className="px-3 py-2">{a.verdict ? <Badge text={a.verdict} /> : "-"}</td>
                      <td className="px-3 py-2">{a.score ? fmt(a.score, 0) : "-"}</td>
                      <td className="px-3 py-2 max-w-md text-xs text-[#8b98ad]">
                        {a.payload?.summary ? String(a.payload.summary).slice(0, 220) : "-"}
                        {!!a.payload?.risk_flags && (a.payload.risk_flags as string[]).length > 0 && (
                          <div className="mt-1 text-red-400">flags: {(a.payload.risk_flags as string[]).join(", ")}</div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </Table>
              {(() => {
                const autoExecuted = (detail.summary?.auto_executed ?? []) as NonNullable<RunNowResult["auto_executed"]>;
                if (autoExecuted.length === 0) return null;
                return (
                <div className="mt-3">
                  <div className="mb-1 text-xs font-semibold uppercase text-green-500">Demo trades taken by this run</div>
                  <Table head={["Coin", "Action", "Status", "Fill price", "Qty"]}>
                    {autoExecuted.map((e, i) => (
                      <tr key={i} className="border-b border-[#1a2231]">
                        <td className="px-3 py-1.5">{e.symbol}</td>
                        <td className="px-3 py-1.5"><Badge text={e.action} /></td>
                        <td className="px-3 py-1.5"><Badge text={e.status} /></td>
                        <td className="px-3 py-1.5">{e.filled_price ?? "-"}</td>
                        <td className="px-3 py-1.5">{e.quantity_base ?? "-"}</td>
                      </tr>
                    ))}
                  </Table>
                </div>
                );
              })()}
              {!!detail.summary?.errors && (detail.summary.errors as string[]).length > 0 && (
                <div className="mt-3 rounded border border-yellow-500/30 bg-yellow-500/5 p-2 text-xs text-yellow-500">
                  {(detail.summary?.errors as string[] | undefined)?.join("; ")}
                </div>
              )}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
