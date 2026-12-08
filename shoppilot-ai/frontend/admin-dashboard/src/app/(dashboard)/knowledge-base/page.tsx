"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { EmptyState, PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { request, upload } from "@/lib/api";

interface Collection {
  id: string;
  name: string;
  description: string | null;
  chunk_size: number;
  chunk_overlap: number;
  top_k: number;
  similarity_threshold: number;
  document_count: number;
  is_active: boolean;
}

interface Document {
  id: string;
  title: string;
  ingestion_status: string;
  ingestion_error: string | null;
  chunk_count: number | null;
  created_at: string;
}

interface RetrievedChunk {
  chunk_id: string;
  document_title: string;
  chunk_index: number;
  content: string;
  score: number;
}

export default function KnowledgeBasePage() {
  const queryClient = useQueryClient();
  const fileInput = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [testQuery, setTestQuery] = useState("");
  const [testResults, setTestResults] = useState<RetrievedChunk[] | null>(null);

  const collections = useQuery<{ items: Collection[]; total: number }>({
    queryKey: ["kb", "collections"],
    queryFn: () => request("/knowledge-base/collections"),
  });

  const documents = useQuery<{ items: Document[] }>({
    queryKey: ["kb", "documents", selected],
    queryFn: () => request(`/knowledge-base/collections/${selected}/documents`),
    enabled: selected !== null,
  });

  const createCollection = useMutation({
    mutationFn: () =>
      request<Collection>("/knowledge-base/collections", {
        method: "POST",
        body: JSON.stringify({ name }),
      }),
    onSuccess: () => {
      setName("");
      void queryClient.invalidateQueries({ queryKey: ["kb", "collections"] });
    },
  });

  const uploadDocument = useMutation({
    mutationFn: (file: File) => upload<{ ingestion_status: string }>(`/knowledge-base/collections/${selected}/documents`, file),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["kb", "documents", selected] }),
  });

  const deleteDocument = useMutation({
    mutationFn: (id: string) => request<void>(`/knowledge-base/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["kb", "documents", selected] }),
  });

  const deleteCollection = useMutation({
    mutationFn: (id: string) => request<void>(`/knowledge-base/collections/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setSelected(null);
      void queryClient.invalidateQueries({ queryKey: ["kb", "collections"] });
    },
  });

  const runRetrievalTest = useMutation({
    mutationFn: () =>
      request<{ chunks: RetrievedChunk[] }>("/knowledge-base/retrieval-test", {
        method: "POST",
        body: JSON.stringify({ query: testQuery, collection_id: selected }),
      }),
    onSuccess: (data) => setTestResults(data.chunks),
  });

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title="Knowledge Base"
        description="Upload policy documents (PDF, DOCX, TXT, Markdown) for the RAG pipeline. Ingestion runs parse → chunk → embed → pgvector."
      />

      <Card className="mb-6">
        <CardHeader>
          <CardTitle>New collection</CardTitle>
        </CardHeader>
        <CardContent className="flex gap-2">
          <Input placeholder="Collection name (e.g. Store Policies)" value={name} onChange={(e) => setName(e.target.value)} />
          <Button disabled={!name || createCollection.isPending} onClick={() => createCollection.mutate()}>
            {createCollection.isPending ? "Creating…" : "Create"}
          </Button>
        </CardContent>
      </Card>

      {collections.isLoading ? (
        <div className="grid gap-3 sm:grid-cols-3">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>
      ) : (collections.data?.items ?? []).length === 0 ? (
        <EmptyState
          title="No collections yet"
          description="Create a collection, then upload policy documents so the Policy agent can answer grounded questions."
        />
      ) : (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            {(collections.data?.items ?? []).map((c) => (
              <button
                key={c.id}
                className={`rounded-xl border p-4 text-left transition ${
                  selected === c.id
                    ? "border-indigo-500 bg-indigo-50 dark:border-indigo-500 dark:bg-indigo-950/40"
                    : "border-neutral-200 bg-white hover:border-indigo-300 dark:border-neutral-800 dark:bg-neutral-900"
                }`}
                onClick={() => { setSelected(c.id); setTestResults(null); }}
              >
                <p className="font-medium text-neutral-900 dark:text-neutral-100">{c.name}</p>
                <p className="mt-1 text-xs text-neutral-500">
                  {c.document_count} docs · top-k {c.top_k} · threshold {c.similarity_threshold}
                </p>
                <div className="mt-2">
                  <Button size="sm" variant="ghost" onClick={((e: React.MouseEvent) => { e.stopPropagation(); if (window.confirm(`Delete "${c.name}"?`)) deleteCollection.mutate(c.id); }) as unknown as () => void}>
                    Delete
                  </Button>
                </div>
              </button>
            ))}
          </div>

          {selected ? (
            <Card>
              <CardHeader className="flex items-center justify-between">
                <CardTitle>Documents</CardTitle>
                <Button size="sm" variant="secondary" disabled={uploadDocument.isPending} onClick={() => fileInput.current?.click()}>
                  {uploadDocument.isPending ? "Ingesting…" : "Upload document"}
                </Button>
              </CardHeader>
              <CardContent className="space-y-3">
                <input
                  ref={fileInput}
                  type="file"
                  accept=".pdf,.docx,.txt,.md,text/plain,text/markdown"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) uploadDocument.mutate(file);
                    e.target.value = "";
                  }}
                />
                {uploadDocument.error ? (
                  <p className="text-sm text-red-600">{(uploadDocument.error as Error).message}</p>
                ) : null}
                {(documents.data?.items ?? []).length === 0 ? (
                  <p className="py-4 text-center text-sm text-neutral-500">No documents uploaded yet.</p>
                ) : (
                  <table className="w-full text-sm">
                    <thead className="text-left text-xs text-neutral-500">
                      <tr>
                        <th className="py-1">Title</th>
                        <th className="py-1">Status</th>
                        <th className="py-1">Chunks</th>
                        <th className="py-1" />
                      </tr>
                    </thead>
                    <tbody>
                      {(documents.data?.items ?? []).map((d) => (
                        <tr key={d.id} className="border-t border-neutral-100 dark:border-neutral-800">
                          <td className="py-1.5">{d.title}</td>
                          <td className="py-1.5">
                            <Badge tone={d.ingestion_status === "completed" ? "success" : d.ingestion_status === "failed" ? "danger" : "warning"}>
                              {d.ingestion_status}
                            </Badge>
                            {d.ingestion_error ? <span className="ml-1 text-xs text-red-500">{d.ingestion_error.slice(0, 60)}</span> : null}
                          </td>
                          <td className="py-1.5">{d.chunk_count ?? "—"}</td>
                          <td className="py-1.5 text-right">
                            <Button size="sm" variant="ghost" onClick={() => deleteDocument.mutate(d.id)}>Delete</Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                {/* Retrieval test */}
                <div className="rounded-lg border border-neutral-100 p-3 dark:border-neutral-800">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-neutral-500">Test retrieval</p>
                  <div className="flex gap-2">
                    <Input
                      placeholder="Query, e.g. How long do refunds take?"
                      value={testQuery}
                      onChange={(e) => setTestQuery(e.target.value)}
                    />
                    <Button disabled={testQuery.length < 2 || runRetrievalTest.isPending} onClick={() => runRetrievalTest.mutate()}>
                      {runRetrievalTest.isPending ? "Searching…" : "Search"}
                    </Button>
                  </div>
                  {testResults ? (
                    testResults.length === 0 ? (
                      <p className="mt-3 text-sm text-neutral-500">No chunks matched (try the exact policy wording).</p>
                    ) : (
                      <div className="mt-3 space-y-2">
                        {testResults.map((c) => (
                          <div key={c.chunk_id} className="rounded-lg bg-neutral-50 p-3 text-sm dark:bg-neutral-800/60">
                            <div className="mb-1 flex items-center gap-2">
                              <Badge tone="info">{c.document_title} #{c.chunk_index}</Badge>
                              <span className="text-xs text-neutral-500">score {c.score}</span>
                            </div>
                            <p className="line-clamp-3 text-neutral-700 dark:text-neutral-300">{c.content}</p>
                          </div>
                        ))}
                      </div>
                    )
                  ) : null}
                </div>
              </CardContent>
            </Card>
          ) : null}
        </div>
      )}
    </div>
  );
}
