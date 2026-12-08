"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { EmptyState, ErrorState, PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { request } from "@/lib/api";

interface Store {
  id: string;
  name: string;
  platform: string;
  base_url: string;
  is_active: boolean;
  is_default: boolean;
}

export default function StoresPage() {
  const queryClient = useQueryClient();
  const [form, setForm] = useState({ name: "", base_url: "", platform: "magento" });

  const stores = useQuery<{ items: Store[]; total: number }>({
    queryKey: ["stores"],
    queryFn: () => request("/stores"),
  });

  const create = useMutation({
    mutationFn: () =>
      request<Store>("/stores", { method: "POST", body: JSON.stringify(form) }),
    onSuccess: () => {
      setForm({ name: "", base_url: "", platform: "magento" });
      void queryClient.invalidateQueries({ queryKey: ["stores"] });
    },
  });

  const update = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: Record<string, unknown> }) =>
      request<Store>(`/stores/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["stores"] }),
  });

  const remove = useMutation({
    mutationFn: (id: string) => request<void>(`/stores/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["stores"] }),
  });

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Stores"
        description="E-commerce storefronts. Magento is the first supported platform; Shopify and WooCommerce arrive later."
      />
      <Card className="mb-6">
        <CardContent className="grid gap-3 p-4 sm:grid-cols-4">
          <Input placeholder="Store name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <Input placeholder="Base URL (https://…)" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
          <Select value={form.platform} onChange={(e) => setForm({ ...form, platform: e.target.value })}>
            <option value="magento">magento</option>
            <option value="shopify">shopify (soon)</option>
            <option value="woocommerce">woocommerce (soon)</option>
          </Select>
          <Button disabled={!form.name || !form.base_url || create.isPending} onClick={() => create.mutate()}>
            {create.isPending ? "Adding…" : "Add store"}
          </Button>
          {create.error ? <p className="text-sm text-red-600 sm:col-span-4">{(create.error as Error).message}</p> : null}
        </CardContent>
      </Card>

      {stores.isLoading ? (
        <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-14" />)}</div>
      ) : stores.error ? (
        <ErrorState description={(stores.error as Error).message} />
      ) : (stores.data?.items ?? []).length === 0 ? (
        <EmptyState
          title="No stores connected"
          description="Add a storefront to scope the assistant's order and product data. Magento credentials are configured per store in Phase 7."
        />
      ) : (
        <div className="space-y-3">
          {(stores.data?.items ?? []).map((store) => (
            <Card key={store.id}>
              <CardContent className="flex flex-wrap items-center gap-3 p-4">
                <div className="flex-1">
                  <p className="font-medium text-neutral-900 dark:text-neutral-100">
                    {store.name}{" "}
                    {store.is_default ? <Badge tone="success">default</Badge> : null}
                    {!store.is_active ? <Badge tone="warning">inactive</Badge> : null}
                  </p>
                  <p className="text-xs text-neutral-500">{store.platform} · {store.base_url}</p>
                </div>
                <div className="flex gap-2">
                  {!store.is_default ? (
                    <Button size="sm" variant="secondary" onClick={() => update.mutate({ id: store.id, patch: { is_default: true } })}>
                      Make default
                    </Button>
                  ) : null}
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => update.mutate({ id: store.id, patch: { is_active: !store.is_active } })}
                  >
                    {store.is_active ? "Deactivate" : "Activate"}
                  </Button>
                  <Button size="sm" variant="danger" onClick={() => { if (window.confirm(`Delete "${store.name}"?`)) remove.mutate(store.id); }}>
                    Delete
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
