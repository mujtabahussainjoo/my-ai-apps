"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { EmptyState, ErrorState, PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { request } from "@/lib/api";

interface Dataset {
  path: string;
  records: number;
  size_bytes: number;
}

interface Run {
  id: string;
  name: string;
  base_model: string;
  provider: string;
  dataset: string;
  status: string;
  external_job_id: string | null;
  notes: string;
  created_at: string;
}

const statusTone = (status: string) =>
  status === "succeeded"
    ? "success"
    : status === "failed" || status === "cancelled"
      ? "danger"
      : "warning";

export default function FinetuningPage() {
  const [limit, setLimit] = useState("200");
  const [name, setName] = useState("");
  const [baseModel, setBaseModel] = useState("gpt-4o-mini-2024-07-18");
  const [dataset, setDataset] = useState("");
  const [notes, setNotes] = useState("");

  const datasets = useQuery<{ datasets: Dataset[] }>({
    queryKey: ["finetuning", "datasets"],
    queryFn: () => request("/finetuning/datasets"),
  });

  const runs = useQuery<{ runs: Run[] }>({
    queryKey: ["finetuning", "runs"],
    queryFn: () => request("/finetuning/runs"),
  });

  const exportDataset = useMutation({
    mutationFn: () =>
      request<{ path: string; records: number; skipped_incomplete: number }>(
        "/finetuning/datasets/export",
        { method: "POST", body: JSON.stringify({ limit: Number(limit) || 200 }) },
      ),
    onSuccess: () => void datasets.refetch(),
  });

  const registerRun = useMutation({
    mutationFn: () =>
      request("/finetuning/runs", {
        method: "POST",
        body: JSON.stringify({
          name,
          base_model: baseModel,
          provider: "openai",
          dataset,
          notes,
        }),
      }),
    onSuccess: () => {
      setName("");
      setNotes("");
      void runs.refetch();
    },
  });

  const advance = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      request(`/finetuning/runs/${id}`, { method: "PATCH", body: JSON.stringify({ status }) }),
    onSuccess: () => void runs.refetch(),
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        title="Fine-tuning"
        description="Export conversation data as fine-tune datasets and track external training runs. Promoting a fine-tuned model stays an explicit step in AI Providers."
      />

      {/* Dataset export */}
      <Card>
        <CardHeader>
          <CardTitle>Export fine-tune dataset (JSONL)</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex items-end gap-2">
            <div>
              <label className="mb-1 block text-xs text-neutral-500">Max records</label>
              <Input
                type="number"
                className="w-32"
                value={limit}
                onChange={(e) => setLimit(e.target.value)}
              />
            </div>
            <Button onClick={() => exportDataset.mutate()} disabled={exportDataset.isPending}>
              {exportDataset.isPending ? "Exporting…" : "Export conversations"}
            </Button>
          </div>
          {exportDataset.data ? (
            <p className="text-xs text-neutral-600 dark:text-neutral-400">
              Wrote <strong>{exportDataset.data.records}</strong> records to{" "}
              <span className="font-mono">{exportDataset.data.path}</span>{" "}
              ({exportDataset.data.skipped_incomplete} incomplete exchanges skipped). PII was
              masked at ingestion; secrets are redacted again on export.
            </p>
          ) : null}
          {exportDataset.isError ? (
            <ErrorState description={(exportDataset.error as Error).message} />
          ) : null}
          {datasets.isLoading ? (
            <Skeleton className="h-16" />
          ) : (datasets.data?.datasets ?? []).length === 0 ? (
            <EmptyState title="No datasets yet" description="Export conversations above." />
          ) : (
            <div className="divide-y divide-neutral-100 dark:divide-neutral-800">
              {(datasets.data?.datasets ?? []).map((d) => (
                <div key={d.path} className="flex items-center justify-between py-2 text-xs">
                  <span className="truncate font-mono">{d.path}</span>
                  <span className="text-neutral-500">
                    {d.records} records · {(d.size_bytes / 1024).toFixed(1)} KB
                  </span>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Register run */}
      <Card>
        <CardHeader>
          <CardTitle>Track a fine-tune run</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-neutral-500">Run name</label>
              <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="support-v1" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-neutral-500">Base model</label>
              <Input value={baseModel} onChange={(e) => setBaseModel(e.target.value)} />
            </div>
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs text-neutral-500">Dataset file</label>
              <Input value={dataset} onChange={(e) => setDataset(e.target.value)} placeholder="finetuning/export/finetune-….jsonl" />
            </div>
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs text-neutral-500">Notes</label>
              <Input value={notes} onChange={(e) => setNotes(e.target.value)} />
            </div>
          </div>
          <Button
            onClick={() => registerRun.mutate()}
            disabled={registerRun.isPending || !name || !dataset}
          >
            {registerRun.isPending ? "Registering…" : "Register run"}
          </Button>
          {registerRun.isError ? (
            <ErrorState description={(registerRun.error as Error).message} />
          ) : null}
        </CardContent>
      </Card>

      {/* Runs */}
      <Card>
        <CardHeader>
          <CardTitle>Tracked runs</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {runs.isLoading ? (
            <div className="space-y-2 p-4">
              <Skeleton className="h-12" />
            </div>
          ) : runs.error ? (
            <ErrorState
              description={(runs.error as Error).message}
              action={<Button onClick={() => void runs.refetch()}>Retry</Button>}
            />
          ) : (runs.data?.runs ?? []).length === 0 ? (
            <EmptyState
              title="No runs tracked"
              description="Register a run after starting training on your provider."
            />
          ) : (
            <div className="divide-y divide-neutral-100 dark:divide-neutral-800">
              {(runs.data?.runs ?? []).map((run) => (
                <div key={run.id} className="px-4 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="truncate text-sm font-medium text-neutral-900 dark:text-neutral-100">
                          {run.name}
                        </span>
                        <Badge tone={statusTone(run.status)}>{run.status}</Badge>
                      </div>
                      <p className="mt-0.5 text-xs text-neutral-500">
                        {run.base_model} · dataset <span className="font-mono">{run.dataset}</span>
                        {run.external_job_id ? ` · job ${run.external_job_id}` : ""}
                      </p>
                      {run.notes ? (
                        <p className="mt-0.5 text-xs text-neutral-500">{run.notes}</p>
                      ) : null}
                    </div>
                    <div className="flex shrink-0 gap-1">
                      <Button size="sm" variant="secondary" onClick={() => advance.mutate({ id: run.id, status: "training" })}>
                        → training
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => advance.mutate({ id: run.id, status: "succeeded" })}>
                        → succeeded
                      </Button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
