"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState, PageHeader } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { request } from "@/lib/api";

interface Overview {
  conversations_total: number;
  conversations_active_24h: number;
  escalated_conversations: number;
  resolution_rate: number;
  escalation_rate: number;
  assistant_messages_24h: number;
  tokens_in: number;
  tokens_out: number;
  avg_latency_ms: number;
  tool_executions_total: number;
  tool_success_rate: number;
  tool_blocked: number;
  open_tickets: number;
  agent_usage: { agent: string; count: number }[];
  daily_messages: { date: string; messages: number }[];
}

function Metric({
  label,
  value,
  detail,
  tone = "neutral",
}: {
  label: string;
  value: string | number;
  detail?: string;
  tone?: "neutral" | "success" | "warning" | "danger";
}) {
  const toneClass =
    tone === "success"
      ? "text-emerald-600 dark:text-emerald-400"
      : tone === "warning"
        ? "text-amber-600 dark:text-amber-400"
        : tone === "danger"
          ? "text-red-600 dark:text-red-400"
          : "text-neutral-900 dark:text-neutral-50";
  return (
    <Card>
      <CardContent className="p-5">
        <p className="text-sm font-medium text-neutral-500 dark:text-neutral-400">{label}</p>
        <p className={`mt-2 text-2xl font-semibold ${toneClass}`}>{value}</p>
        {detail ? <p className="mt-1 text-xs text-neutral-500 dark:text-neutral-400">{detail}</p> : null}
      </CardContent>
    </Card>
  );
}

export default function OverviewPage() {
  const { data, isLoading, error, refetch } = useQuery<Overview>({
    queryKey: ["analytics", "overview"],
    queryFn: () => request<Overview>("/analytics/overview"),
    refetchInterval: 30_000,
  });

  if (error) {
    return (
      <div className="mx-auto max-w-6xl">
        <PageHeader title="Overview" />
        <ErrorState description={(error as Error).message} action={<Button onClick={() => void refetch()}>Retry</Button>} />
      </div>
    );
  }

  const maxDaily = Math.max(1, ...(data?.daily_messages.map((d) => d.messages) ?? [1]));

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Overview"
        description="Live platform metrics across conversations, AI usage, tool execution and escalation."
      />
      {isLoading || !data ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Metric
              label="Conversations"
              value={data.conversations_total}
              detail={`${data.conversations_active_24h} active in the last 24h`}
            />
            <Metric
              label="AI resolution rate"
              value={`${data.resolution_rate}%`}
              detail={`${data.escalated_conversations} escalated`}
              tone={data.resolution_rate >= 80 ? "success" : "warning"}
            />
            <Metric
              label="Escalation rate"
              value={`${data.escalation_rate}%`}
              detail={`${data.open_tickets} open tickets`}
              tone={data.escalation_rate > 20 ? "warning" : "neutral"}
            />
            <Metric
              label="Assistant messages (24h)"
              value={data.assistant_messages_24h}
              detail={`avg latency ${data.avg_latency_ms} ms`}
            />
            <Metric label="Tokens used" value={(data.tokens_in + data.tokens_out).toLocaleString()} detail={`${data.tokens_in.toLocaleString()} in / ${data.tokens_out.toLocaleString()} out`} />
            <Metric
              label="Tool success rate"
              value={`${data.tool_success_rate}%`}
              detail={`${data.tool_executions_total} executions · ${data.tool_blocked} blocked`}
              tone={data.tool_success_rate >= 70 ? "success" : "warning"}
            />
            <Metric label="Agent usage" value={data.agent_usage.length} detail="distinct agents used" />
            <Metric label="Avg response time" value={`${data.avg_latency_ms} ms`} detail="assistant messages" />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Messages — last 7 days</CardTitle>
              </CardHeader>
              <CardContent>
                {data.daily_messages.length === 0 ? (
                  <p className="py-8 text-center text-sm text-neutral-500">No messages in the last 7 days.</p>
                ) : (
                  <div className="flex h-40 items-end gap-2">
                    {data.daily_messages.map((day) => (
                      <div key={day.date} className="flex flex-1 flex-col items-center gap-1">
                        <div
                          className="w-full rounded-t bg-indigo-500/80"
                          style={{ height: `${(day.messages / maxDaily) * 100}%` }}
                          title={`${day.date}: ${day.messages}`}
                        />
                        <span className="text-[10px] text-neutral-500">{day.date.slice(5)}</span>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Agent usage</CardTitle>
              </CardHeader>
              <CardContent>
                {data.agent_usage.length === 0 ? (
                  <p className="py-8 text-center text-sm text-neutral-500">
                    No agent activity yet — try the{" "}
                    <Link href="/playground" className="text-indigo-600 hover:underline">
                      Agent Playground
                    </Link>
                    .
                  </p>
                ) : (
                  <div className="space-y-2">
                    {data.agent_usage
                      .sort((a, b) => b.count - a.count)
                      .map((a) => (
                        <div key={a.agent} className="flex items-center gap-3">
                          <Badge tone="info">{a.agent.replace("_", " ")}</Badge>
                          <div className="h-2 flex-1 overflow-hidden rounded-full bg-neutral-100 dark:bg-neutral-800">
                            <div
                              className="h-full rounded-full bg-indigo-500"
                              style={{
                                width: `${(a.count / Math.max(...data.agent_usage.map((x) => x.count))) * 100}%`,
                              }}
                            />
                          </div>
                          <span className="w-10 text-right text-xs text-neutral-500">{a.count}</span>
                        </div>
                      ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
