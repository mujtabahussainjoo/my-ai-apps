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

interface Agent {
  key: string;
  instructions: string;
  is_enabled: boolean;
  source: string;
  allowed_tools: string[];
}

export default function AgentsPage() {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");

  const agents = useQuery<Agent[]>({
    queryKey: ["agents"],
    queryFn: () => request<Agent[]>("/agents"),
  });

  const update = useMutation({
    mutationFn: ({ key, instructions, is_enabled }: { key: string; instructions?: string; is_enabled?: boolean }) =>
      request<Agent>(`/agents/${key}`, { method: "PATCH", body: JSON.stringify({ instructions, is_enabled }) }),
    onSuccess: () => {
      setEditing(null);
      void queryClient.invalidateQueries({ queryKey: ["agents"] });
    },
  });

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Agents"
        description="Runtime agent instructions (from the database, falling back to config/agents definitions) and allowed tools."
      />
      {agents.isLoading ? (
        <div className="space-y-3">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>
      ) : agents.error ? (
        <ErrorState description={(agents.error as Error).message} />
      ) : (
        <div className="space-y-4">
          {(agents.data ?? []).map((agent) => (
            <Card key={agent.key}>
              <CardHeader className="flex items-center justify-between">
                <CardTitle className="flex items-center gap-2">
                  {agent.key.replace("_", " ")}
                  <Badge tone={agent.source === "database" ? "info" : "neutral"}>{agent.source}</Badge>
                  {!agent.is_enabled ? <Badge tone="warning">disabled</Badge> : null}
                </CardTitle>
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" onClick={() => { setEditing(agent.key); setDraft(agent.instructions); }}>
                    Edit instructions
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => update.mutate({ key: agent.key, is_enabled: !agent.is_enabled })}
                  >
                    {agent.is_enabled ? "Disable" : "Enable"}
                  </Button>
                </div>
              </CardHeader>
              <CardContent>
                {agent.allowed_tools.length > 0 ? (
                  <div className="mb-2 flex flex-wrap gap-1">
                    {agent.allowed_tools.map((t) => (
                      <Badge key={t} tone="neutral">{t}</Badge>
                    ))}
                  </div>
                ) : null}
                {editing === agent.key ? (
                  <div className="space-y-2">
                    <Textarea rows={8} value={draft} onChange={(e) => setDraft(e.target.value)} />
                    <div className="flex gap-2">
                      <Button size="sm" onClick={() => update.mutate({ key: agent.key, instructions: draft })} disabled={update.isPending}>
                        {update.isPending ? "Saving…" : "Save"}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
                    </div>
                  </div>
                ) : (
                  <p className="whitespace-pre-wrap text-sm text-neutral-600 dark:text-neutral-400">{agent.instructions}</p>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
