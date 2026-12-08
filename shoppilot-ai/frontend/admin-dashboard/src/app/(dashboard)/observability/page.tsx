"use client";

import { useQuery } from "@tanstack/react-query";

import { EmptyState, ErrorState, PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { request } from "@/lib/api";

interface MetricSeries {
  labels: Record<string, string>;
  value: number;
}

interface MetricFamily {
  name: string;
  help: string;
  labels: string[];
  series: MetricSeries[];
}

const fmt = (v: number) => (Number.isInteger(v) ? String(v) : v.toFixed(2));

export default function ObservabilityPage() {
  const snapshot = useQuery<{ families: MetricFamily[]; health: Record<string, string> }>({
    queryKey: ["observability", "snapshot"],
    refetchInterval: 30_000,
    queryFn: () => request("/observability/snapshot"),
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        title="Observability"
        description="Live operational and AI-performance metrics. Raw exposition: /api/metrics (Prometheus). Alert rules and the Grafana dashboard ship in infrastructure/monitoring/."
      />

      {snapshot.isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-20" />
          ))}
        </div>
      ) : snapshot.error ? (
        <ErrorState
          description={(snapshot.error as Error).message}
          action={<Button onClick={() => void snapshot.refetch()}>Retry</Button>}
        />
      ) : !snapshot.data ? (
        <EmptyState title="No metrics yet" description="Counters appear as traffic flows." />
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle>Dependency health</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-2">
              {Object.entries(snapshot.data.health).map(([dep, state]) => (
                <Badge key={dep} tone={state === "ok" ? "success" : "danger"}>
                  {dep}: {state}
                </Badge>
              ))}
            </CardContent>
          </Card>

          <div className="grid gap-4 md:grid-cols-2">
            {snapshot.data.families.map((family) => {
              const total = family.series.reduce((sum, s) => sum + s.value, 0);
              return (
                <Card key={family.name}>
                  <CardHeader>
                    <CardTitle className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs">{family.name}</span>
                      <span className="text-xs text-neutral-500">Σ {fmt(total)}</span>
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <p className="mb-2 text-xs text-neutral-500">{family.help}</p>
                    <div className="max-h-40 space-y-1 overflow-y-auto">
                      {family.series.slice(0, 12).map((s, i) => (
                        <div
                          key={i}
                          className="flex items-center justify-between gap-2 text-xs"
                        >
                          <span className="truncate font-mono text-neutral-600 dark:text-neutral-400">
                            {Object.entries(s.labels)
                              .map(([k, v]) => `${k}=${v}`)
                              .join(" ") || "total"}
                          </span>
                          <span className="font-semibold text-neutral-900 dark:text-neutral-100">
                            {fmt(s.value)}
                          </span>
                        </div>
                      ))}
                    </div>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
