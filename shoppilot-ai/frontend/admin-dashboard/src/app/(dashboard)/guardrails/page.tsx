"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ErrorState, PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/input";
import { request } from "@/lib/api";

interface Event {
  message_id: string;
  conversation_id: string;
  flags: string[];
  role: string;
  created_at: string;
}

export default function GuardrailsPage() {
  const queryClient = useQueryClient();
  const [draftOverride, setDraftOverride] = useState<string | null>(null);

  const policy = useQuery<{ policy: Record<string, unknown> }>({
    queryKey: ["guardrails", "policy"],
    queryFn: () => request("/guardrails/policy"),
  });
  const draft = draftOverride ?? JSON.stringify(policy.data?.policy ?? {}, null, 2);

  const events = useQuery<{ items: Event[]; total: number }>({
    queryKey: ["guardrails", "events"],
    queryFn: () => request("/guardrails/events"),
  });


  const save = useMutation({
    mutationFn: () => request("/guardrails/policy", { method: "PUT", body: JSON.stringify({ policy: JSON.parse(draft) }) }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["guardrails", "policy"] }),
  });

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Guardrails"
        description="Tenant policy (merged over config/guardrails defaults) and recent guardrail events. Deterministic checks run before any LLM."
      />
      <div className="space-y-4">
        <Card>
          <CardHeader className="flex items-center justify-between">
            <CardTitle>Effective policy (YAML/JSON)</CardTitle>
            <Button size="sm" disabled={save.isPending} onClick={() => save.mutate()}>
              {save.isPending ? "Saving…" : "Save policy"}
            </Button>
          </CardHeader>
          <CardContent>
            {policy.isLoading ? (
              <Skeleton className="h-64" />
            ) : policy.error ? (
              <ErrorState description={(policy.error as Error).message} />
            ) : save.error ? (
              <p className="mb-2 text-sm text-red-600">{(save.error as Error).message}</p>
            ) : null}
            <Textarea rows={16} value={draft} onChange={(e) => setDraftOverride(e.target.value)} className="font-mono text-xs" />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Recent guardrail events</CardTitle>
          </CardHeader>
          <CardContent>
            {events.isLoading ? (
              <Skeleton className="h-40" />
            ) : (events.data?.items ?? []).length === 0 ? (
              <p className="py-6 text-center text-sm text-neutral-500">No flagged content so far — guardrails have been silent.</p>
            ) : (
              <div className="space-y-2">
                {(events.data?.items ?? []).map((e) => (
                  <div key={e.message_id} className="rounded-lg border border-neutral-100 p-3 text-sm dark:border-neutral-800">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {e.flags.map((f) => (
                        <Badge key={f} tone={f.includes("pii") ? "warning" : "danger"}>{f}</Badge>
                      ))}
                      <span className="text-xs text-neutral-500">{new Date(e.created_at).toLocaleString()}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
