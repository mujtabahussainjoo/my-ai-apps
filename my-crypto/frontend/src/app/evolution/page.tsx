"use client";

import { useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Badge, Button, Card, Empty, ErrorNote, Hint, PageHeader, Spinner, Table, fmt } from "@/components/ui";

type EvolutionStatus = {
  agent_state: string;
  optimizer_ready: boolean;
  closed_agent_trades: number;
  min_trades_required: number;
  weights: Record<string, number>;
  weights_version: number;
  weights_adopted: boolean;
  min_confidence_trade_override: number | null;
  rubric_params: Record<string, unknown>;
  rubric_profile_version: number | null;
  memory_counts: Record<string, number>;
  recent_memory: { kind: string; symbol: string | null; strength: number; text: string }[];
  optimizations: { applied: boolean; reason: string; proposed_params: Record<string, unknown>; created_at: string }[];
};

const WEIGHT_LABELS: Record<string, string> = {
  technical: "Technical",
  fundamental: "Fundamentals",
  chart: "Chart structure",
  sentiment: "Sentiment",
  liquidity: "Liquidity",
};

const RULE_PARAM_LABELS: Record<string, string> = {
  rsi_band: "RSI sweet-spot band",
  adx_gate: "ADX trend-strength gate",
  breakout_bonus: "Breakout bonus",
  breakdown_penalty: "Breakdown penalty",
  volume_bonus: "Volume-confirmation bonus",
};

export default function EvolutionPage() {
  const { data: status, isLoading, mutate } = useSWR<EvolutionStatus>("/api/v1/agents/evolution", api, { refreshInterval: 60000 });
  const [rolling, setRolling] = useState(false);
  const [rollError, setRollError] = useState<string | null>(null);
  const [rollDone, setRollDone] = useState<string | null>(null);

  async function rollback() {
    if (!confirm("Undo the latest adopted strategy change and restore the previous state?")) return;
    setRolling(true);
    setRollError(null);
    setRollDone(null);
    try {
      const result = await api<{ rolled_back: boolean; reason: string }>("/api/v1/agents/evolution/rollback", { method: "POST" });
      setRollDone(result.reason);
      mutate();
    } catch (e) {
      setRollError(e instanceof Error ? e.message : "Rollback failed");
    } finally {
      setRolling(false);
    }
  }

  const weights = status?.weights ?? {};
  const rubric = (status?.rubric_params ?? {}) as Record<string, unknown>;

  return (
    <div>
      <PageHeader
        title="Self-Evolution"
        subtitle="The AI learns from its own closed trades and labeled signals, tunes its risk dials, and evolves its scoring rules — every change is validated out-of-sample, shadow-checked, audited, and reversible"
        actions={
          <Button onClick={rollback} disabled={rolling || !status?.weights_adopted}>
            {rolling ? "Rolling back…" : "Roll back last change"}
          </Button>
        }
      />
      <ErrorNote message={rollError} />
      {rollDone && (
        <div className="mb-4 rounded border border-green-500/30 bg-green-500/10 p-3 text-sm text-green-400">{rollDone}</div>
      )}

      {isLoading || !status ? (
        <Spinner />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card
            title="Status"
            hint="Evolution stays dormant until the agent has closed enough trades (minimum 20) so changes are grounded in real results, never noise."
          >
            <div className="space-y-2 text-sm">
              <div className="flex items-center justify-between">
                <span className="text-[#8b98ad]">Agent state</span>
                <Badge text={status.agent_state} />
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[#8b98ad]">
                  Optimizer readiness <Hint text="Closed agent trades available for the optimizer. Needs at least 20." />
                </span>
                <span>
                  {status.closed_agent_trades}/{status.min_trades_required}{" "}
                  {status.optimizer_ready ? <Badge text="ready" /> : <Badge text="collecting data" />}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[#8b98ad]">Strategy version</span>
                <span>{status.weights_adopted ? `v${status.weights_version} (AI-adopted)` : "default (never changed)"}</span>
              </div>
              {status.min_confidence_trade_override !== null && (
                <div className="flex items-center justify-between">
                  <span className="text-[#8b98ad]">Confidence bar (override)</span>
                  <span>{status.min_confidence_trade_override}/100</span>
                </div>
              )}
              <div className="flex items-center justify-between">
                <span className="text-[#8b98ad]">Rubric profile</span>
                <span>{status.rubric_profile_version ? `v${status.rubric_profile_version}` : "default thresholds"}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[#8b98ad]">Memory</span>
                <span className="text-xs">
                  {Object.entries(status.memory_counts).length === 0
                    ? "empty — fills as trades close"
                    : Object.entries(status.memory_counts)
                        .map(([k, v]) => `${k}: ${v}`)
                        .join(" · ")}
                </span>
              </div>
            </div>
          </Card>

          <Card
            title="Scoring weights"
            hint="How much each analysis domain counts toward the final decision. The optimizer may retune these when backtest evidence says a different balance performs better out-of-sample."
          >
            <div className="space-y-2">
              {Object.entries(weights).map(([key, value]) => (
                <div key={key} className="flex items-center gap-2">
                  <span className="w-28 text-xs text-[#8b98ad]">{WEIGHT_LABELS[key] ?? key}</span>
                  <div className="h-2 flex-1 overflow-hidden rounded bg-[#1a2231]">
                    <div className="h-full bg-blue-500" style={{ width: `${value * 100}%` }} />
                  </div>
                  <span className="w-12 text-right text-xs">{fmt(value, 2)}</span>
                </div>
              ))}
              <div className="pt-1 text-xs text-[#8b98ad]">
                Rule params:{" "}
                {Object.entries(rubric).length === 0
                  ? "default"
                  : Object.entries(rubric)
                      .map(([k, v]) => `${RULE_PARAM_LABELS[k] ?? k} = ${Array.isArray(v) ? v.join("–") : String(v)}`)
                      .join(" · ")}
              </div>
            </div>
          </Card>

          <Card
            title="Lessons the AI remembers"
            hint="Written after each closed trade or failed signal. These are injected into every analysis cycle so the AI avoids repeating mistakes."
            className="lg:col-span-2"
          >
            {status.recent_memory.length === 0 ? (
              <Empty message="No lessons yet — they appear after the first agent trades close" />
            ) : (
              <div className="space-y-2">
                {status.recent_memory.map((m, i) => (
                  <div key={i} className="rounded border border-[#1a2231] bg-[#0d1320] p-2 text-xs">
                    <div className="mb-1 flex gap-2">
                      <Badge text={m.kind} />
                      {m.symbol && <span className="text-[#8b98ad]">{m.symbol}</span>}
                      <span className="text-[#8b98ad]">strength {fmt(m.strength, 2)}</span>
                    </div>
                    {m.text}
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card
            title="Evolution audit trail"
            hint="Every optimization attempt — applied or rejected — with the reason. Rejections are normal: the guards refuse changes that do not improve out-of-sample results."
            className="lg:col-span-2"
          >
            {status.optimizations.length === 0 ? (
              <Empty message="No optimization attempts yet — starts automatically once 20 agent trades have closed" />
            ) : (
              <Table head={["When", "Outcome", "What & why"]}>
                {status.optimizations.map((o, i) => (
                  <tr key={i} className="border-b border-[#1a2231]">
                    <td className="px-3 py-2 text-xs">{new Date(o.created_at).toLocaleString()}</td>
                    <td className="px-3 py-2">
                      <Badge text={o.applied ? "applied" : "rejected"} />
                    </td>
                    <td className="px-3 py-2 max-w-2xl text-xs text-[#8b98ad]">{o.reason}</td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
