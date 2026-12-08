/** Chat session state: persistence + streaming turns. */

import { useCallback, useEffect, useRef, useState } from "react";

import { WidgetApi } from "@/services/widget-api";
import type { ChatMessage, RequiredDetail, Suggestion, TurnMeta, WidgetConfig } from "@/types";

const SESSION_STORAGE_KEY = "shoppilot-widget-session";

function loadSessionId(): string {
  const existing = localStorage.getItem(SESSION_STORAGE_KEY);
  if (existing) return existing;
  const fresh = `w-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  localStorage.setItem(SESSION_STORAGE_KEY, fresh);
  return fresh;
}

export function useChat(api: WidgetApi) {
  const [config, setConfig] = useState<WidgetConfig | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sessionId] = useState(loadSessionId);
  const streamingMessageId = useRef<string>("");

  const addMessage = useCallback((message: ChatMessage) => {
    setMessages((prev) => [...prev, message]);
  }, []);

  const updateLast = useCallback((content: string) => {
    setMessages((prev) => {
      const next = [...prev];
      const last = next[next.length - 1];
      if (last && last.id === streamingMessageId.current) {
        next[next.length - 1] = { ...last, content: last.content + content };
      }
      return next;
    });
  }, []);

  useEffect(() => {
    void (async () => {
      try {
        const [c, history] = await Promise.all([api.config(), api.history(sessionId)]);
        setConfig(c);
        if (history.length > 0) setMessages(history);
        else
          setMessages([
            {
              id: "welcome",
              role: "assistant",
              content: c.welcome_message,
              // Conversation starters: clickable chips on the welcome bubble.
              suggestions: (c.conversation_starters ?? []).map(
                (label) => ({ label, type: "prompt", intent: null }) as Suggestion,
              ),
            },
          ]);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load the widget.");
      }
    })();
  }, [api, sessionId]);

  const send = useCallback(
    async (text: string, details?: Record<string, string>) => {
      const message = text.trim();
      if (!message || isStreaming) return;
      setError(null);
      addMessage({ id: `c-${Date.now()}`, role: "customer", content: message });
      streamingMessageId.current = `a-${Date.now()}`;
      addMessage({ id: streamingMessageId.current, role: "assistant", content: "" });
      setIsStreaming(true);
      try {
        const meta: TurnMeta = await api.chat(
          sessionId,
          message,
          { onDelta: (chunk) => updateLast(chunk) },
          details,
        );
        const finishedId = meta.message_id ?? streamingMessageId.current;
        const freshForm: RequiredDetail[] | undefined =
          meta.required_details.length > 0 ? meta.required_details : undefined;
        const freshChips: Suggestion[] | undefined =
          meta.suggestions.length > 0 ? meta.suggestions : undefined;
        setMessages((prev) =>
          prev.map((m) => {
            const next: ChatMessage = { ...m };
            // Forms and chips from previous turns are cleared; a fresh
            // structured ask or follow-up suggestions replace them.
            next.required_details = freshForm;
            next.suggestions = freshChips;
            if (m.id === streamingMessageId.current) {
              next.id = finishedId;
              next.rating = null;
            }
            return next;
          }),
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : "Something went wrong.");
        setMessages((prev) =>
          prev.filter((m) => m.id !== streamingMessageId.current || m.content !== ""),
        );
      } finally {
        setIsStreaming(false);
      }
    },
    [api, sessionId, addMessage, updateLast, isStreaming],
  );

  const rate = useCallback(
    async (messageId: string | undefined, rating: number) => {
      if (!messageId) return;
      setMessages((prev) =>
        prev.map((m) => (m.id === messageId ? { ...m, rating } : m)),
      );
      try {
        await api.feedback(sessionId, messageId, rating);
      } catch {
        /* feedback failure is silent for the customer */
      }
    },
    [api, sessionId],
  );

  return { config, messages, isStreaming, error, send, rate, sessionId };
}
