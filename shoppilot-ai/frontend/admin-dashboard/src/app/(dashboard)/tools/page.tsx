"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { EmptyState, ErrorState, PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { request } from "@/lib/api";

/* ------------------------------------------------------------------ types */

interface ToolMeta {
  name: string;
  description: string;
  requires_confirmation: boolean;
  timeout_seconds: number;
  rest_endpoints: string[];
  enabled: boolean;
}

interface ParamSpec {
  name: string;
  type: string;
  required: boolean;
  location: string;
  description?: string;
}

interface CustomTool {
  id: string;
  name: string;
  title: string;
  description: string;
  platform: string;
  api_kind: string;
  http_method: string;
  endpoint: string;
  graphql_query: string | null;
  params: ParamSpec[];
  auth_mode: string;
  requires_confirmation: boolean;
  timeout_seconds: number;
  enabled: boolean;
  has_token: boolean;
}

const AGENT_FOR: Record<string, string> = {
  magento_order_get: "Order agent",
  magento_order_list: "Order agent",
  magento_order_cancel: "Order agent",
  magento_refund_create: "Order agent",
  magento_return_create: "Order agent",
  magento_product_search: "Product agent",
  magento_product_get: "Product agent",
  magento_inventory_check: "Product agent",
  magento_store_config: "All agents (context)",
  kb_retrieve: "Policy agent",
  ticket_create: "Support / Escalation",
  conversation_summarize: "Support / Escalation",
};

const PLATFORM_TONE: Record<string, "info" | "success" | "warning" | "neutral" | "danger"> = {
  magento: "warning",
  shopify: "success",
  woocommerce: "info",
  custom: "neutral",
};

const PLATFORMS = ["magento", "shopify", "woocommerce", "custom"];
const PARAM_TYPES = ["string", "number", "integer", "boolean"];
const PARAM_LOCATIONS = ["path", "query", "body", "graphql_variables"];

const emptyForm = {
  name: "",
  title: "",
  description: "",
  platform: "custom",
  api_kind: "rest",
  http_method: "GET",
  endpoint: "",
  graphql_query: "",
  auth_mode: "store_integration",
  token: "",
  base_url: "",
  requires_confirmation: false,
  timeout_seconds: 10,
  enabled: true,
};

/* -------------------------------------------------------------------- page */

export default function ToolSettingsPage() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<"builtin" | "custom">("builtin");
  const [actionError, setActionError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState({ ...emptyForm });
  const [params, setParams] = useState<ParamSpec[]>([]);

  const builtin = useQuery<{ tools: ToolMeta[] }>({
    queryKey: ["tools", "settings"],
    queryFn: () => request("/tools/settings"),
  });

  const custom = useQuery<{ tools: CustomTool[] }>({
    queryKey: ["tools", "custom"],
    queryFn: () => request("/tools/custom"),
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["tools"] });
  };

  const toggleBuiltin = useMutation({
    mutationFn: ({ name, enabled }: { name: string; enabled: boolean }) =>
      request(`/tools/settings/${name}`, { method: "PUT", body: JSON.stringify({ enabled, settings: {} }) }),
    onSuccess: invalidate,
    onError: (e) => setActionError((e as Error).message),
  });

  const saveCustom = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      editingId
        ? request(`/tools/custom/${editingId}`, { method: "PATCH", body: JSON.stringify(payload) })
        : request("/tools/custom", { method: "POST", body: JSON.stringify(payload) }),
    onSuccess: () => {
      setShowForm(false);
      setEditingId(null);
      invalidate();
    },
    onError: (e) => setActionError((e as Error).message),
  });

  const deleteCustom = useMutation({
    mutationFn: (id: string) => request(`/tools/custom/${id}`, { method: "DELETE" }),
    onSuccess: invalidate,
    onError: (e) => setActionError((e as Error).message),
  });

  const openForm = (tool?: CustomTool) => {
    setActionError(null);
    if (tool) {
      setEditingId(tool.id);
      setForm({
        name: tool.name.replace(/^custom_/, ""),
        title: tool.title,
        description: tool.description,
        platform: tool.platform,
        api_kind: tool.api_kind,
        http_method: tool.http_method,
        endpoint: tool.endpoint,
        graphql_query: tool.graphql_query ?? "",
        auth_mode: tool.auth_mode,
        token: "",
        base_url: "",
        requires_confirmation: tool.requires_confirmation,
        timeout_seconds: tool.timeout_seconds,
        enabled: tool.enabled,
      });
      setParams(tool.params);
    } else {
      setEditingId(null);
      setForm({ ...emptyForm });
      setParams([]);
    }
    setShowForm(true);
  };

  const submitForm = () => {
    saveCustom.mutate({ ...form, params });
  };

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title="Tool Settings"
        description="Govern the AI's tool calls: built-in platform tools plus your own REST/GraphQL tools for Magento, Shopify, WooCommerce or any custom API. Disabled tools leave the agents' registry on the next turn."
        actions={
          tab === "custom" ? (
            <Button size="sm" onClick={() => openForm()}>
              + Add custom tool
            </Button>
          ) : undefined
        }
      />
      {actionError ? (
        <div className="mb-3">
          <ErrorState description={actionError} action={<Button onClick={() => setActionError(null)}>Dismiss</Button>} />
        </div>
      ) : null}

      {/* Tabs */}
      <div className="mb-4 flex gap-1 rounded-xl border border-neutral-200 bg-neutral-100 p-1 dark:border-neutral-800 dark:bg-neutral-900">
        {(
          [
            ["builtin", "Built-in tools"],
            ["custom", "Custom tools"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`flex-1 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
              tab === key
                ? "bg-white text-neutral-900 shadow-sm dark:bg-neutral-800 dark:text-neutral-100"
                : "text-neutral-500 hover:text-neutral-800 dark:hover:text-neutral-200"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Built-in tools */}
      {tab === "builtin" ? (
        builtin.isLoading ? (
          <div className="space-y-2">
            {Array.from({ length: 8 }).map((_, i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        ) : builtin.error ? (
          <ErrorState description={(builtin.error as Error).message} action={<Button onClick={() => void builtin.refetch()}>Retry</Button>} />
        ) : (
          <div className="overflow-hidden rounded-xl border border-neutral-200 dark:border-neutral-800">
            <table className="w-full text-sm">
              <thead className="bg-neutral-50 text-left text-xs text-neutral-500 dark:bg-neutral-900">
                <tr>
                  <th className="px-3 py-2">Tool / Platform API</th>
                  <th className="px-3 py-2">Agent</th>
                  <th className="px-3 py-2 text-right">Enabled</th>
                </tr>
              </thead>
              <tbody>
                {(builtin.data?.tools ?? []).map((tool) => (
                  <tr
                    key={tool.name}
                    className={`border-t border-neutral-100 dark:border-neutral-800 ${tool.enabled ? "bg-white dark:bg-neutral-900" : "opacity-60"}`}
                  >
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-medium text-neutral-900 dark:text-neutral-100">{tool.name}</span>
                        {tool.requires_confirmation ? <Badge tone="warning">confirm</Badge> : null}
                      </div>
                      <p className="mt-0.5 text-xs text-neutral-500">{tool.description}</p>
                      {tool.rest_endpoints.length > 0 ? (
                        <p className="mt-0.5 font-mono text-[11px] text-neutral-400">{tool.rest_endpoints.join(" · ")}</p>
                      ) : null}
                    </td>
                    <td className="px-3 py-2 text-xs">{AGENT_FOR[tool.name] ?? "—"}</td>
                    <td className="px-3 py-2 text-right">
                      <Toggle
                        checked={tool.enabled}
                        disabled={toggleBuiltin.isPending}
                        onChange={(enabled) => toggleBuiltin.mutate({ name: tool.name, enabled })}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : null}

      {/* Custom tools */}
      {tab === "custom" ? (
        custom.isLoading ? (
          <Skeleton className="h-24" />
        ) : custom.error ? (
          <ErrorState description={(custom.error as Error).message} action={<Button onClick={() => void custom.refetch()}>Retry</Button>} />
        ) : (custom.data?.tools ?? []).length === 0 ? (
          <EmptyState
            title="No custom tools yet"
            description="Add REST or GraphQL endpoints from any platform — Shopify, WooCommerce, your own backend — and the agents can call them in chat."
            action={<Button onClick={() => openForm()}>+ Add custom tool</Button>}
          />
        ) : (
          <div className="space-y-3">
            {(custom.data?.tools ?? []).map((tool) => (
              <Card key={tool.id} className={tool.enabled ? "" : "opacity-60"}>
                <CardContent className="p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">{tool.title}</span>
                        <Badge tone={PLATFORM_TONE[tool.platform] ?? "neutral"}>{tool.platform}</Badge>
                        <Badge tone={tool.api_kind === "graphql" ? "info" : "neutral"}>{tool.api_kind}</Badge>
                        <Badge tone="neutral">
                          {tool.http_method}
                        </Badge>
                        {tool.requires_confirmation ? <Badge tone="warning">confirm</Badge> : null}
                        {tool.enabled ? null : <Badge tone="danger">disabled</Badge>}
                      </div>
                      <p className="mt-1 text-xs text-neutral-500">{tool.description}</p>
                      <p className="mt-1 break-all font-mono text-[11px] text-neutral-400">
                        {tool.endpoint}
                      </p>
                      {tool.params.length > 0 ? (
                        <p className="mt-1 text-[11px] text-neutral-400">
                          params: {tool.params.map((p) => `${p.name}:${p.type}${p.required ? "!" : ""}`).join(", ")}
                        </p>
                      ) : null}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() =>
                          saveCustom.mutate({ ...form, ...{ name: tool.name.replace(/^custom_/, "") }, enabled: !tool.enabled, title: tool.title, description: tool.description, platform: tool.platform, api_kind: tool.api_kind, http_method: tool.http_method, endpoint: tool.endpoint, graphql_query: tool.graphql_query, params: tool.params, auth_mode: tool.auth_mode, requires_confirmation: tool.requires_confirmation, timeout_seconds: tool.timeout_seconds })
                        }
                      >
                        {tool.enabled ? "Disable" : "Enable"}
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => openForm(tool)}>
                        Edit
                      </Button>
                      <Button size="sm" variant="danger" onClick={() => deleteCustom.mutate(tool.id)}>
                        Delete
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )
      ) : null}

      {/* Add / edit modal */}
      {showForm ? (
        <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4 pt-16">
          <Card className="w-full max-w-2xl">
            <CardHeader>
              <CardTitle>{editingId ? "Edit custom tool" : "Add custom tool"}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Tool name (lowercase, underscores)">
                  <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="shopify_orders" />
                </Field>
                <Field label="Title (shown to admins)">
                  <Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Shopify recent orders" />
                </Field>
                <Field label="Platform">
                  <select
                    className="h-9 w-full rounded-lg border border-neutral-300 bg-white px-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
                    value={form.platform}
                    onChange={(e) => setForm({ ...form, platform: e.target.value })}
                  >
                    {PLATFORMS.map((platform) => (
                      <option key={platform} value={platform}>
                        {platform}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="API kind">
                  <select
                    className="h-9 w-full rounded-lg border border-neutral-300 bg-white px-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
                    value={form.api_kind}
                    onChange={(e) =>
                      setForm({ ...form, api_kind: e.target.value, http_method: e.target.value === "graphql" ? "POST" : form.http_method })
                    }
                  >
                    <option value="rest">REST</option>
                    <option value="graphql">GraphQL</option>
                  </select>
                </Field>
                {form.api_kind === "rest" ? (
                  <Field label="HTTP method">
                    <select
                      className="h-9 w-full rounded-lg border border-neutral-300 bg-white px-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
                      value={form.http_method}
                      onChange={(e) => setForm({ ...form, http_method: e.target.value })}
                    >
                      {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </select>
                  </Field>
                ) : null}
                <Field label={form.endpoint.startsWith("http") || true ? "Endpoint (path appended to store base URL, or absolute URL; {placeholders} allowed)" : "Endpoint"}>
                  <Input value={form.endpoint} onChange={(e) => setForm({ ...form, endpoint: e.target.value })} placeholder="/admin/api/2024-01/orders.json" />
                </Field>
                <Field label="Authentication">
                  <select
                    className="h-9 w-full rounded-lg border border-neutral-300 bg-white px-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
                    value={form.auth_mode}
                    onChange={(e) => setForm({ ...form, auth_mode: e.target.value })}
                  >
                    <option value="store_integration">Store integration token (configured in Stores)</option>
                    <option value="bearer">Inline Bearer token (stored encrypted)</option>
                    <option value="none">None (public endpoint)</option>
                  </select>
                </Field>
                {form.auth_mode === "bearer" ? (
                  <>
                    <Field label="Base URL (optional when absolute endpoint)">
                      <Input value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://api.example.com" />
                    </Field>
                    <Field label={editingId ? "New token (leave empty to keep)" : "Bearer token"}>
                      <Input type="password" value={form.token} onChange={(e) => setForm({ ...form, token: e.target.value })} />
                    </Field>
                  </>
                ) : null}
                <Field label="Timeout (seconds)">
                  <Input
                    type="number"
                    className="w-28"
                    value={form.timeout_seconds}
                    onChange={(e) => setForm({ ...form, timeout_seconds: Number(e.target.value) || 10 })}
                  />
                </Field>
              </div>

              <Field label="Description (tells the AI when to use this tool)">
                <Input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="List recent Shopify orders for reporting questions" />
              </Field>

              {form.api_kind === "graphql" ? (
                <Field label="GraphQL query (variables use the declared params)">
                  <textarea
                    className="min-h-28 w-full rounded-lg border border-neutral-300 bg-white px-3 py-2 font-mono text-xs dark:border-neutral-700 dark:bg-neutral-900"
                    value={form.graphql_query}
                    onChange={(e) => setForm({ ...form, graphql_query: e.target.value })}
                    placeholder={"query($limit: Int!) { orders(first: $limit) { edges { node { name totalPrice } } } }"}
                  />
                </Field>
              ) : null}

              {/* Params editor */}
              <div>
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-xs font-medium text-neutral-600 dark:text-neutral-300">Parameter fields</span>
                  <Button size="sm" variant="secondary" onClick={() => setParams([...params, { name: "", type: "string", required: false, location: form.api_kind === "graphql" ? "graphql_variables" : "query" }])}>
                    + Add field
                  </Button>
                </div>
                <div className="space-y-2">
                  {params.map((param, index) => (
                    <div key={index} className="grid grid-cols-12 items-center gap-2">
                      <Input
                        className="col-span-3"
                        placeholder="name"
                        value={param.name}
                        onChange={(e) => {
                          const next = [...params];
                          next[index] = { ...param, name: e.target.value };
                          setParams(next);
                        }}
                      />
                      <select
                        className="col-span-2 h-9 rounded-lg border border-neutral-300 bg-white px-1 text-xs dark:border-neutral-700 dark:bg-neutral-900"
                        value={param.type}
                        onChange={(e) => {
                          const next = [...params];
                          next[index] = { ...param, type: e.target.value };
                          setParams(next);
                        }}
                      >
                        {PARAM_TYPES.map((t) => (
                          <option key={t} value={t}>
                            {t}
                          </option>
                        ))}
                      </select>
                      <select
                        className="col-span-3 h-9 rounded-lg border border-neutral-300 bg-white px-1 text-xs dark:border-neutral-700 dark:bg-neutral-900"
                        value={param.location}
                        onChange={(e) => {
                          const next = [...params];
                          next[index] = { ...param, location: e.target.value };
                          setParams(next);
                        }}
                      >
                        {PARAM_LOCATIONS.map((l) => (
                          <option key={l} value={l}>
                            {l}
                          </option>
                        ))}
                      </select>
                      <label className="col-span-2 flex items-center gap-1 text-xs text-neutral-500">
                        <input
                          type="checkbox"
                          className="h-4 w-4 accent-indigo-600"
                          checked={param.required}
                          onChange={(e) => {
                            const next = [...params];
                            next[index] = { ...param, required: e.target.checked };
                            setParams(next);
                          }}
                        />
                        required
                      </label>
                      <Button size="sm" variant="ghost" className="col-span-2" onClick={() => setParams(params.filter((_, i) => i !== index))}>
                        Remove
                      </Button>
                    </div>
                  ))}
                </div>
              </div>

              <label className="flex items-center gap-2 text-xs text-neutral-600 dark:text-neutral-300">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-indigo-600"
                  checked={form.requires_confirmation}
                  onChange={(e) => setForm({ ...form, requires_confirmation: e.target.checked })}
                />
                Require explicit customer confirmation before calling (for dangerous actions)
              </label>

              <div className="flex justify-end gap-2">
                <Button variant="ghost" onClick={() => setShowForm(false)}>
                  Cancel
                </Button>
                <Button onClick={submitForm} disabled={saveCustom.isPending || !form.name || !form.title || !form.endpoint}>
                  {saveCustom.isPending ? "Saving…" : editingId ? "Save changes" : "Create tool"}
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      ) : null}
    </div>
  );
}

/* ---------------------------------------------------------------- helpers */

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <label className="mb-1 block text-xs text-neutral-500">{label}</label>
      {children}
    </div>
  );
}

function Toggle({
  checked,
  disabled,
  onChange,
}: {
  checked: boolean;
  disabled?: boolean;
  onChange: (enabled: boolean) => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={checked}
      className={`relative inline-flex h-6 w-11 items-center rounded-full transition ${
        checked ? "bg-indigo-600" : "bg-neutral-300 dark:bg-neutral-700"
      }`}
      disabled={disabled}
      onClick={() => onChange(!checked)}
    >
      <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition ${checked ? "translate-x-6" : "translate-x-1"}`} />
    </button>
  );
}
