"use client";

import { useMutation } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { PageHeader } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { request } from "@/lib/api";

interface TurnResult {
  conversation_id: string;
  response: string;
  intent: string | null;
  intent_method: string | null;
  agent_key: string | null;
  escalated: boolean;
  degraded_reason: string | null;
  citations: { document: string; chunk_index: number; score: number }[] | null;
  latency_ms: number;
}

interface ChatMessage {
  role: "customer" | "assistant";
  content: string;
  meta?: TurnResult;
}

const SAMPLES = [
  "Where is my order?",
  "What is your refund policy?",
  "Recommend a laptop under 50000",
  "I want to cancel order #123456",
  "I need a support ticket",
];

export default function PlaygroundPage() {
  const sessionId = useRef<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");

  const ensureSessionId = () => {
    sessionId.current ??= `playground-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    return sessionId.current;
  };

  const turn = useMutation({
    mutationFn: (message: string) =>
      request<TurnResult>("/chat", {
        method: "POST",
        body: JSON.stringify({ session_id: ensureSessionId(), message }),
      }),
    onSuccess: (result) => {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: result.response, meta: result },
      ]);
    },
    onError: (err) => {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: `Request blocked: ${(err as Error).message}` },
      ]);
    },
  });

  const send = (message: string) => {
    if (!message.trim() || turn.isPending) return;
    setMessages((prev) => [...prev, { role: "customer", content: message }]);
    setInput("");
    turn.mutate(message);
  };

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title="Agent Playground"
        description="Test the multi-agent engine against the live orchestrator: intent routing, tools, guardrails and RAG."
      />
      <Card className="flex h-[70vh] flex-col">
        <CardContent className="flex flex-1 flex-col gap-3 overflow-y-auto p-4">
          {messages.length === 0 ? (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 text-center">
              <p className="text-sm text-neutral-500">Send a message to see intent classification, agent routing and tool execution.</p>
              <div className="flex flex-wrap justify-center gap-2">
                {SAMPLES.map((s) => (
                  <Button key={s} size="sm" variant="secondary" onClick={() => send(s)}>
                    {s}
                  </Button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m, i) => (
              <div key={i} className={`max-w-[85%] rounded-xl p-3 text-sm ${m.role === "customer" ? "self-end bg-indigo-600 text-white" : "self-start bg-neutral-100 dark:bg-neutral-800"}`}>
                <p className="whitespace-pre-wrap">{m.content}</p>
                {m.meta ? (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500 dark:text-neutral-400">
                    <Badge tone="info">{m.meta.intent ?? "—"}</Badge>
                    <Badge>{m.meta.agent_key ?? "—"}</Badge>
                    {m.meta.escalated ? <Badge tone="warning">escalated</Badge> : null}
                    {m.meta.degraded_reason ? <Badge tone="warning">{m.meta.degraded_reason}</Badge> : null}
                    {m.meta.citations?.length ? <Badge tone="success">cited {m.meta.citations[0].document}</Badge> : null}
                    <span>{m.meta.latency_ms} ms</span>
                  </div>
                ) : null}
              </div>
            ))
          )}
          {turn.isPending ? <div className="self-start text-xs text-neutral-500">Thinking…</div> : null}
        </CardContent>
        <div className="border-t border-neutral-100 p-3 dark:border-neutral-800">
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              send(input);
            }}
          >
            <Input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Type a customer message…" />
            <Button type="submit" disabled={!input.trim() || turn.isPending}>Send</Button>
          </form>
        </div>
      </Card>
    </div>
  );
}
