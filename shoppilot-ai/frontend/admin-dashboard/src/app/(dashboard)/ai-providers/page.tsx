"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { EmptyState, ErrorState, PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { request } from "@/lib/api";

interface Provider {
  id: string;
  name: string;
  provider_type: string;
  api_base_url: string | null;
  is_enabled: boolean;
  is_default: boolean;
  credential_masked: string | null;
  credential_last_rotated_at: string | null;
}

interface ModelOut {
  id: string;
  provider_id: string;
  name: string;
  model_id: string;
  purpose: string;
  temperature: number;
  max_output_tokens: number;
  cost_per_input_token: number | null;
  cost_per_output_token: number | null;
  is_enabled: boolean;
  is_default_for_purpose: boolean;
}

interface Meta {
  purposes: string[];
  provider_types: string[];
}

const PURPOSES_LABEL: Record<string, string> = {
  conversation: "Conversation",
  intent_classification: "Intent classification",
  embedding: "Embedding",
  reranking: "Reranking",
  evaluation: "Evaluation",
  summarization: "Summarization",
};

export default function ProvidersPage() {
  const queryClient = useQueryClient();
  const [form, setForm] = useState({ name: "", provider_type: "openai", api_key: "", api_base_url: "" });
  const [testResult, setTestResult] = useState<Record<string, { ok: boolean; detail: string }>>({});
  const [modelForm, setModelForm] = useState({ provider_id: "", name: "", model_id: "", purpose: "conversation", is_default_for_purpose: false });

  const meta = useQuery<Meta>({ queryKey: ["ai", "meta"], queryFn: () => request<Meta>("/ai/meta") });
  const providers = useQuery<{ items: Provider[]; total: number }>({
    queryKey: ["ai", "providers"],
    queryFn: () => request("/ai/providers"),
  });
  const models = useQuery<{ [providerId: string]: ModelOut[] }>({
    queryKey: ["ai", "models"],
    queryFn: async () => {
      const list = providers.data?.items ?? [];
      const entries = await Promise.all(
        list.map(async (p) => {
          const models = await request<ModelOut[]>(`/ai/providers/${p.id}/models`);
          return [p.id, models] as const;
        }),
      );
      return Object.fromEntries(entries);
    },
    enabled: providers.isSuccess,
  });

  const createProvider = useMutation({
    mutationFn: () =>
      request<Provider>("/ai/providers", {
        method: "POST",
        body: JSON.stringify({
          name: form.name,
          provider_type: form.provider_type,
          api_key: form.api_key || undefined,
          api_base_url: form.api_base_url || undefined,
        }),
      }),
    onSuccess: () => {
      setForm({ name: "", provider_type: "openai", api_key: "", api_base_url: "" });
      void queryClient.invalidateQueries({ queryKey: ["ai", "providers"] });
    },
  });

  const testConnection = useMutation({
    mutationFn: (id: string) => request<{ ok: boolean; detail: string }>(`/ai/providers/${id}/test`, { method: "POST" }),
    onSuccess: (result, id) => setTestResult((prev) => ({ ...prev, [id]: result })),
  });

  const deleteProvider = useMutation({
    mutationFn: (id: string) => request<void>(`/ai/providers/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["ai", "providers"] }),
  });

  const rotateKey = useMutation({
    mutationFn: ({ id, api_key }: { id: string; api_key: string }) =>
      request<Provider>(`/ai/providers/${id}`, { method: "PATCH", body: JSON.stringify({ api_key }) }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["ai", "providers"] }),
  });

  const createModel = useMutation({
    mutationFn: () =>
      request<ModelOut>("/ai/models", {
        method: "POST",
        body: JSON.stringify({
          provider_id: modelForm.provider_id,
          name: modelForm.name,
          model_id: modelForm.model_id,
          purpose: modelForm.purpose,
          is_default_for_purpose: modelForm.is_default_for_purpose,
        }),
      }),
    onSuccess: () => {
      setModelForm({ provider_id: "", name: "", model_id: "", purpose: "conversation", is_default_for_purpose: false });
      void queryClient.invalidateQueries({ queryKey: ["ai", "models"] });
    },
  });

  const deleteModel = useMutation({
    mutationFn: (id: string) => request<void>(`/ai/models/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["ai", "models"] }),
  });

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title="AI Providers"
        description="Configure LLM providers, credentials (encrypted at rest) and per-purpose models."
      />

      {/* Create provider */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>Add provider</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 sm:grid-cols-5">
          <Input placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <Select value={form.provider_type} onChange={(e) => setForm({ ...form, provider_type: e.target.value })}>
            {(meta.data?.provider_types ?? ["openai"]).map((t) => (
              <option key={t} value={t}>{t}</option>
            ))}
          </Select>
          <Input placeholder="API key" type="password" value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} />
          <Input placeholder="Base URL (optional)" value={form.api_base_url} onChange={(e) => setForm({ ...form, api_base_url: e.target.value })} />
          <Button
            disabled={!form.name || createProvider.isPending}
            onClick={() => createProvider.mutate()}
          >
            {createProvider.isPending ? "Adding…" : "Add provider"}
          </Button>
          {createProvider.error ? (
            <p className="text-sm text-red-600 sm:col-span-5">{(createProvider.error as Error).message}</p>
          ) : null}
        </CardContent>
      </Card>

      {/* Providers list */}
      {providers.isLoading ? (
        <div className="space-y-3">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>
      ) : providers.error ? (
        <ErrorState description={(providers.error as Error).message} />
      ) : (providers.data?.items ?? []).length === 0 ? (
        <EmptyState
          title="No providers configured"
          description="Add an LLM provider (OpenAI, Anthropic, Gemini, Ollama or any OpenAI-compatible endpoint) to enable the AI engine."
        />
      ) : (
        <div className="space-y-4">
          {(providers.data?.items ?? []).map((provider) => (
            <Card key={provider.id}>
              <CardHeader className="flex items-center justify-between">
                <CardTitle className="flex items-center gap-2">
                  {provider.name}
                  <Badge tone="info">{provider.provider_type}</Badge>
                  {provider.is_default ? <Badge tone="success">default</Badge> : null}
                  {!provider.is_enabled ? <Badge tone="warning">disabled</Badge> : null}
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex flex-wrap items-center gap-2 text-sm text-neutral-600 dark:text-neutral-400">
                  <span>Credential: <code className="rounded bg-neutral-100 px-1 dark:bg-neutral-800">{provider.credential_masked ?? "none"}</code></span>
                  {provider.credential_last_rotated_at ? (
                    <span className="text-xs">rotated {new Date(provider.credential_last_rotated_at).toLocaleString()}</span>
                  ) : null}
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={() => testConnection.mutate(provider.id)} disabled={testConnection.isPending}>
                    {testConnection.isPending && testConnection.variables === provider.id ? "Testing…" : "Test connection"}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      const key = window.prompt("New API key");
                      if (key) rotateKey.mutate({ id: provider.id, api_key: key });
                    }}
                  >
                    Rotate key
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    onClick={() => {
                      if (window.confirm(`Delete provider "${provider.name}"? Models are removed too.`)) deleteProvider.mutate(provider.id);
                    }}
                  >
                    Delete
                  </Button>
                  {testResult[provider.id] ? (
                    <Badge tone={testResult[provider.id].ok ? "success" : "danger"}>
                      {testResult[provider.id].ok ? "reachable" : testResult[provider.id].detail}
                    </Badge>
                  ) : null}
                </div>

                {/* Models for this provider */}
                <div className="rounded-lg border border-neutral-100 dark:border-neutral-800">
                  <div className="flex items-center justify-between px-3 py-2">
                    <span className="text-xs font-semibold uppercase tracking-wide text-neutral-500">Models</span>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setModelForm({ ...modelForm, provider_id: provider.id })}
                    >
                      + Register model
                    </Button>
                  </div>
                  {(models.data?.[provider.id] ?? []).length === 0 ? (
                    <p className="px-3 pb-2 text-xs text-neutral-500">No models registered.</p>
                  ) : (
                    <table className="w-full text-sm">
                      <thead className="text-left text-xs text-neutral-500">
                        <tr>
                          <th className="px-3 py-1">Name</th>
                          <th className="px-3 py-1">Model ID</th>
                          <th className="px-3 py-1">Purpose</th>
                          <th className="px-3 py-1">Default</th>
                          <th className="px-3 py-1" />
                        </tr>
                      </thead>
                      <tbody>
                        {(models.data?.[provider.id] ?? []).map((m) => (
                          <tr key={m.id} className="border-t border-neutral-100 dark:border-neutral-800">
                            <td className="px-3 py-1.5">{m.name}</td>
                            <td className="px-3 py-1.5 font-mono text-xs">{m.model_id}</td>
                            <td className="px-3 py-1.5">{PURPOSES_LABEL[m.purpose] ?? m.purpose}</td>
                            <td className="px-3 py-1.5">{m.is_default_for_purpose ? <Badge tone="success">yes</Badge> : "—"}</td>
                            <td className="px-3 py-1.5 text-right">
                              <Button size="sm" variant="ghost" onClick={() => deleteModel.mutate(m.id)}>Remove</Button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                  {modelForm.provider_id === provider.id ? (
                    <div className="grid gap-2 border-t border-neutral-100 p-3 sm:grid-cols-5 dark:border-neutral-800">
                      <Input placeholder="Display name" value={modelForm.name} onChange={(e) => setModelForm({ ...modelForm, name: e.target.value })} />
                      <Input placeholder="Model ID (e.g. gpt-4o-mini)" value={modelForm.model_id} onChange={(e) => setModelForm({ ...modelForm, model_id: e.target.value })} />
                      <Select value={modelForm.purpose} onChange={(e) => setModelForm({ ...modelForm, purpose: e.target.value })}>
                        {(meta.data?.purposes ?? []).map((p) => (
                          <option key={p} value={p}>{PURPOSES_LABEL[p] ?? p}</option>
                        ))}
                      </Select>
                      <label className="flex items-center gap-2 text-sm">
                        <input type="checkbox" checked={modelForm.is_default_for_purpose} onChange={(e) => setModelForm({ ...modelForm, is_default_for_purpose: e.target.checked })} />
                        Default
                      </label>
                      <div className="flex gap-2">
                        <Button size="sm" disabled={!modelForm.name || !modelForm.model_id || createModel.isPending} onClick={() => createModel.mutate()}>
                          Save
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setModelForm({ provider_id: "", name: "", model_id: "", purpose: "conversation", is_default_for_purpose: false })}>
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
