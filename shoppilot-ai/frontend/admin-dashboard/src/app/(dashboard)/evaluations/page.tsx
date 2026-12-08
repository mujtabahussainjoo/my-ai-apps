"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { EmptyState, ErrorState, PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { request } from "@/lib/api";

interface Dataset {
  id: string;
  name: string;
  category: string;
  version: number;
  case_count: number;
  created_at: string | null;
}

interface Run {
  id: string;
  dataset_id: string;
  status: string;
  category: string | null;
  started_at: string | null;
  completed_at: string | null;
  gate_passed: boolean | null;
}

interface GateVerdict {
  metric: string;
  score: number | null;
  threshold: number;
  passed: boolean;
  reason: string;
}

interface CaseMetric {
  case_id?: string;
  metric: string;
  score: number | null;
  passed: boolean | null;
  details: Record<string, unknown>;
}

interface CaseReport {
  case_id: string;
  passed: boolean;
  error: string | null;
  metrics: CaseMetric[];
}

interface RunReport {
  run_id: string;
  dataset: string;
  category: string;
  metrics: Record<string, number>;
  cases: CaseReport[];
  gate: { passed: boolean; verdicts: GateVerdict[] };
}

const categoryTone = (category: string) =>
  category === "security" ? "danger" : category === "agents" ? "info" : "warning";

export default function EvaluationsPage() {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);

  const datasets = useQuery<{ datasets: Dataset[] }>({
    queryKey: ["evaluations", "datasets"],
    queryFn: () => request("/evaluations/datasets"),
  });

  const runs = useQuery<{ runs: Run[] }>({
    queryKey: ["evaluations", "runs"],
    queryFn: () => request("/evaluations/runs"),
  });

  const sync = useMutation({
    mutationFn: () => request("/evaluations/datasets/sync", { method: "POST" }),
    onSuccess: () => void datasets.refetch(),
  });

  const runDataset = useMutation({
    mutationFn: (datasetId: string) =>
      request<RunReport>("/evaluations/runs", {
        method: "POST",
        body: JSON.stringify({ dataset_id: datasetId }),
      }),
    onSuccess: (report) => {
      setSelected(report.run_id);
      void queryClient.invalidateQueries({ queryKey: ["evaluations", "runs"] });
    },
  });

  const runDetail = useQuery<{ run: Run; results: CaseMetric[] }>({
    queryKey: ["evaluations", "run", selected],
    enabled: selected !== null,
    queryFn: () => request(`/evaluations/runs/${selected}`),
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        title="Evaluations"
        description="Automated evaluation datasets, runs and regression gates — RAG quality, LLM answers, agent routing and security probes."
        actions={
          <Button onClick={() => sync.mutate()} disabled={sync.isPending}>
            {sync.isPending ? "Syncing…" : "Sync built-in datasets"}
          </Button>
        }
      />

      {sync.isError ? (
        <ErrorState
          description={(sync.error as Error).message}
          action={<Button onClick={() => sync.reset()}>Dismiss</Button>}
        />
      ) : null}

      {/* Datasets */}
      <Card>
        <CardHeader>
          <CardTitle>Datasets</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {datasets.isLoading ? (
            <div className="space-y-2 p-4">
              {Array.from({ length: 3 }).map((_, i) => (
                <Skeleton key={i} className="h-12" />
              ))}
            </div>
          ) : datasets.error ? (
            <ErrorState
              description={(datasets.error as Error).message}
              action={<Button onClick={() => void datasets.refetch()}>Retry</Button>}
            />
          ) : (datasets.data?.datasets ?? []).length === 0 ? (
            <EmptyState
              title="No datasets yet"
              description="Sync the built-in evaluation datasets to get started."
            />
          ) : (
            <div className="divide-y divide-neutral-100 dark:divide-neutral-800">
              {(datasets.data?.datasets ?? []).map((dataset) => (
                <div key={dataset.id} className="flex items-center justify-between gap-3 px-4 py-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-sm font-medium text-neutral-900 dark:text-neutral-100">
                        {dataset.name}
                      </span>
                      <Badge tone={categoryTone(dataset.category)}>{dataset.category}</Badge>
                      <span className="text-xs text-neutral-500">v{dataset.version}</span>
                    </div>
                    <p className="mt-0.5 text-xs text-neutral-500">
                      {dataset.case_count} cases
                    </p>
                  </div>
                  <Button
                    size="sm"
                    onClick={() => runDataset.mutate(dataset.id)}
                    disabled={runDataset.isPending}
                  >
                    {runDataset.isPending && runDataset.variables === dataset.id
                      ? "Running…"
                      : "Run"}
                  </Button>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Latest report */}
      {runDataset.data && !runDataset.isPending ? (
        <Card>
          <CardHeader>
            <CardTitle>
              Latest report — {runDataset.data.dataset}{" "}
              <Badge tone={runDataset.data.gate.passed ? "success" : "danger"}>
                gate {runDataset.data.gate.passed ? "passed" : "failed"}
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {Object.entries(runDataset.data.metrics).map(([metric, score]) => (
                <div
                  key={metric}
                  className="rounded-lg border border-neutral-200 p-2 dark:border-neutral-800"
                >
                  <p className="truncate text-xs text-neutral-500">{metric}</p>
                  <p className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
                    {score.toFixed(3)}
                  </p>
                </div>
              ))}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="text-left text-neutral-500">
                  <tr>
                    <th className="py-1">Case</th>
                    <th className="py-1">Result</th>
                    <th className="py-1">Metrics</th>
                    <th className="py-1">Error</th>
                  </tr>
                </thead>
                <tbody>
                  {runDataset.data.cases.map((c) => (
                    <tr key={c.case_id} className="border-t border-neutral-100 dark:border-neutral-800">
                      <td className="py-1 font-mono">{c.case_id}</td>
                      <td className="py-1">{c.passed ? "✅" : "❌"}</td>
                      <td className="py-1 font-mono">
                        {c.metrics
                          .map((m) => `${m.metric}=${m.score === null ? "—" : m.score.toFixed(2)}`)
                          .join(", ")}
                      </td>
                      <td className="py-1 text-red-600 dark:text-red-400">{c.error ?? ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <p className="mb-1 text-xs font-medium text-neutral-500">Gate verdicts</p>
              <div className="space-y-1">
                {runDataset.data.gate.verdicts.map((v) => (
                  <p key={v.metric} className="text-xs">
                    <Badge tone={v.passed ? "success" : "danger"}>
                      {v.passed ? "pass" : "fail"}
                    </Badge>{" "}
                    <span className="font-mono">{v.metric}</span> —{" "}
                    {v.score === null ? "missing" : v.score.toFixed(3)} vs {v.threshold.toFixed(2)}
                    {v.reason ? ` (${v.reason})` : ""}
                  </p>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      ) : null}
      {runDataset.isError ? (
        <ErrorState
          description={(runDataset.error as Error).message}
          action={<Button onClick={() => runDataset.reset()}>Dismiss</Button>}
        />
      ) : null}

      {/* Run history */}
      <Card>
        <CardHeader>
          <CardTitle>Run history</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {runs.isLoading ? (
            <div className="space-y-2 p-4">
              {Array.from({ length: 3 }).map((_, i) => (
                <Skeleton key={i} className="h-10" />
              ))}
            </div>
          ) : runs.error ? (
            <ErrorState
              description={(runs.error as Error).message}
              action={<Button onClick={() => void runs.refetch()}>Retry</Button>}
            />
          ) : (runs.data?.runs ?? []).length === 0 ? (
            <EmptyState
              title="No runs yet"
              description="Execute a dataset above to produce the first evaluation report."
            />
          ) : (
            <div className="divide-y divide-neutral-100 dark:divide-neutral-800">
              {(runs.data?.runs ?? []).map((run) => (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => setSelected(run.id)}
                  className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-neutral-50 dark:hover:bg-neutral-800/50"
                >
                  <div className="flex items-center gap-2">
                    <Badge tone={run.status === "completed" ? "success" : "warning"}>
                      {run.status}
                    </Badge>
                    {run.gate_passed === null ? null : (
                      <Badge tone={run.gate_passed ? "success" : "danger"}>
                        gate {run.gate_passed ? "passed" : "failed"}
                      </Badge>
                    )}
                    <span className="text-xs text-neutral-500">{run.category}</span>
                  </div>
                  <span className="text-xs text-neutral-500">
                    {run.completed_at ? new Date(run.completed_at).toLocaleString() : "—"}
                  </span>
                </button>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Selected run detail */}
      {selected && runDetail.data ? (
        <Card>
          <CardHeader>
            <CardTitle>Run {runDetail.data.run.id.slice(0, 8)} — persisted results</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="text-left text-neutral-500">
                  <tr>
                    <th className="py-1">Case</th>
                    <th className="py-1">Metric</th>
                    <th className="py-1">Score</th>
                    <th className="py-1">Passed</th>
                  </tr>
                </thead>
                <tbody>
                  {runDetail.data.results.map((r, i) => (
                    <tr
                      key={`${r.case_id ?? "case"}-${r.metric}-${i}`}
                      className="border-t border-neutral-100 dark:border-neutral-800"
                    >
                      <td className="py-1 font-mono">{r.case_id ?? "—"}</td>
                      <td className="py-1 font-mono">{r.metric}</td>
                      <td className="py-1">{r.score === null ? "—" : r.score.toFixed(3)}</td>
                      <td className="py-1">
                        {r.passed === null ? "—" : r.passed ? "✅" : "❌"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
