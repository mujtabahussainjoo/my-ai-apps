"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { EmptyState, ErrorState, PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { request } from "@/lib/api";

interface ConversationRow {
  id: string;
  session_id: string;
  status: string;
  escalated: boolean;
  last_intent: string | null;
  last_agent_key: string | null;
  token_usage: { tokens_in?: number; tokens_out?: number };
  created_at: string;
}

interface Message {
  id: string;
  role: string;
  content: string;
  intent: string | null;
  agent_key: string | null;
  tokens_in: number | null;
  tokens_out: number | null;
  latency_ms: number | null;
  created_at: string;
}

export default function ConversationsPage() {
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState<string | null>(null);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [confirmingBulk, setConfirmingBulk] = useState(false);
  const queryClient = useQueryClient();

  const list = useQuery<{ items: ConversationRow[]; total: number }>({
    queryKey: ["conversations", page],
    queryFn: () => request(`/conversations?page=${page}&page_size=15`),
  });

  const items = list.data?.items ?? [];
  const allChecked = items.length > 0 && items.every((c) => checked.has(c.id));
  const someChecked = items.some((c) => checked.has(c.id));

  const toggleOne = (id: string) => {
    setChecked((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAll = () => {
    setChecked(allChecked ? new Set() : new Set(items.map((c) => c.id)));
  };

  const remove = useMutation({
    mutationFn: (id: string) => request(`/conversations/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setConfirmingDelete(null);
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      setSelected(null);
    },
  });

  const removeMany = useMutation({
    mutationFn: (ids: string[]) =>
      request<{ deleted: number; requested: number }>("/conversations/delete-bulk", {
        method: "POST",
        body: JSON.stringify({ ids }),
      }),
    onSuccess: () => {
      setConfirmingBulk(false);
      setChecked(new Set());
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      setSelected(null);
    },
  });

  const detail = useQuery<{ messages: Message[]; status: string; escalated: boolean }>({
    queryKey: ["conversations", selected],
    queryFn: () => request(`/conversations/${selected}`),
    enabled: selected !== null,
  });

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Conversations"
        description="Customer conversations with intents, agents, token usage and escalation status."
        actions={
          <Link href="/playground">
            <Button size="sm">Test an agent</Button>
          </Link>
        }
      />
      {checked.size > 0 ? (
        <div className="mb-3 flex items-center gap-3 rounded-xl border border-neutral-200 bg-neutral-50 px-4 py-2 dark:border-neutral-800 dark:bg-neutral-900">
          <span className="text-sm text-neutral-700 dark:text-neutral-300">
            {checked.size} selected
          </span>
          {confirmingBulk ? (
            <>
              <Button size="sm" variant="danger" disabled={removeMany.isPending} onClick={() => removeMany.mutate([...checked])}>
                {removeMany.isPending ? "Deleting…" : `Delete ${checked.size} conversation(s)`}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirmingBulk(false)}>
                Cancel
              </Button>
            </>
          ) : (
            <>
              <Button size="sm" variant="danger" onClick={() => setConfirmingBulk(true)}>
                Delete selected
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setChecked(new Set())}>
                Clear selection
              </Button>
            </>
          )}
        </div>
      ) : null}

      {list.isLoading ? (
        <div className="space-y-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-14" />)}</div>
      ) : list.error ? (
        <ErrorState description={(list.error as Error).message} action={<Button onClick={() => void list.refetch()}>Retry</Button>} />
      ) : (list.data?.items ?? []).length === 0 ? (
        <EmptyState
          title="No conversations yet"
          description="Conversations appear here as soon as customers or your team start chatting."
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-5">
          <div className="lg:col-span-2">
            <div className="overflow-hidden rounded-xl border border-neutral-200 dark:border-neutral-800">
              <table className="w-full text-sm">
                <thead className="bg-neutral-50 text-left text-xs text-neutral-500 dark:bg-neutral-900">
                  <tr>
                    <th className="w-8 px-3 py-2">
                      <input
                        type="checkbox"
                        aria-label="Select all"
                        className="h-4 w-4 accent-indigo-600"
                        checked={allChecked}
                        ref={(el) => {
                          if (el) el.indeterminate = !allChecked && someChecked;
                        }}
                        onChange={toggleAll}
                      />
                    </th>
                    <th className="px-3 py-2">Session</th>
                    <th className="px-3 py-2">Status</th>
                    <th className="px-3 py-2">Intent</th>
                    <th className="px-3 py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {(list.data?.items ?? []).map((c) => (
                    <tr
                      key={c.id}
                      className={`cursor-pointer border-t border-neutral-100 dark:border-neutral-800 ${
                        selected === c.id ? "bg-indigo-50 dark:bg-indigo-950/40" : "bg-white dark:bg-neutral-900"
                      }`}
                      onClick={() => setSelected(c.id)}
                    >
                      <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          aria-label={`Select ${c.session_id}`}
                          className="h-4 w-4 accent-indigo-600"
                          checked={checked.has(c.id)}
                          onChange={() => toggleOne(c.id)}
                        />
                      </td>
                      <td className="px-3 py-2 font-mono text-xs">{c.session_id.slice(0, 14)}…</td>
                      <td className="px-3 py-2">
                        {c.escalated ? <Badge tone="warning">escalated</Badge> : <Badge tone={c.status === "open" ? "info" : "neutral"}>{c.status}</Badge>}
                      </td>
                      <td className="px-3 py-2 text-xs">{c.last_intent ?? "—"}</td>
                      <td className="px-3 py-2 text-right">
                        {confirmingDelete === c.id ? (
                          <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()}>
                            <Button
                              size="sm"
                              variant="danger"
                              disabled={remove.isPending}
                              onClick={() => remove.mutate(c.id)}
                            >
                              {remove.isPending ? "Deleting…" : "Confirm"}
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => setConfirmingDelete(null)}>
                              Cancel
                            </Button>
                          </div>
                        ) : (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={(e) => {
                              e.stopPropagation();
                              setConfirmingDelete(c.id);
                            }}
                          >
                            Delete
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex items-center gap-2">
              <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Prev</Button>
              <span className="text-xs text-neutral-500">Page {page} · {list.data?.total ?? 0} total</span>
              <Button size="sm" variant="secondary" disabled={page * 15 >= (list.data?.total ?? 0)} onClick={() => setPage((p) => p + 1)}>Next</Button>
            </div>
          </div>

          <div className="lg:col-span-3">
            {selected ? (
              <Card>
                <CardContent className="p-4">
                  {detail.isLoading ? (
                    <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-16" />)}</div>
                  ) : (
                    <div className="space-y-3">
                      {(detail.data?.messages ?? []).map((m) => (
                        <div key={m.id} className={`rounded-lg p-3 text-sm ${m.role === "customer" ? "bg-neutral-100 dark:bg-neutral-800" : "bg-indigo-50 dark:bg-indigo-950/40"}`}>
                          <div className="mb-1 flex items-center gap-2 text-xs text-neutral-500">
                            <Badge tone={m.role === "customer" ? "neutral" : "info"}>{m.role}</Badge>
                            {m.intent ? <span>intent: {m.intent}</span> : null}
                            {m.agent_key ? <span>agent: {m.agent_key}</span> : null}
                            {m.latency_ms ? <span>{m.latency_ms} ms</span> : null}
                          </div>
                          <p className="whitespace-pre-wrap text-neutral-800 dark:text-neutral-200">{m.content}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>
            ) : (
              <EmptyState title="Select a conversation" description="Pick a conversation on the left to inspect its full message history." />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
