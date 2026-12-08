/** Embeddable chat widget UI (mobile-responsive, brandable). */

import { useEffect, useRef, useState } from "react";

import type { ChatMessage, RequiredDetail, Suggestion } from "@/types";
import type { useChat } from "@/hooks/use-chat";
import { SuggestedActions } from "@/components/suggested-actions";
import { SuggestedPrompts } from "@/components/suggested-prompts";

interface ChatWindowProps {
  chat: ReturnType<typeof useChat>;
  open: boolean;
  onClose: () => void;
}

export function ChatWindow({ chat, open, onClose }: ChatWindowProps) {
  const config = chat.config;
  const [input, setInput] = useState("");
  const [drafts, setDrafts] = useState<Record<string, Record<string, string>>>({});
  const endRef = useRef<HTMLDivElement>(null);

  const selectSuggestion = (label: string) => {
    if (!chat.isStreaming) void chat.send(label);
  };

  const submitDetails = (message: ChatMessage, fields: RequiredDetail[]) => {
    const draft = drafts[message.id] ?? {};
    const values = fields.map((f) => (draft[f.key] ?? "").trim());
    if (values.some((v) => !v)) return;
    const details = Object.fromEntries(fields.map((f, i) => [f.key, values[i]]));
    const display = fields.map((f, i) => `${f.label}: ${values[i]}`).join("\n");
    void chat.send(display, details);
  };

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chat.messages, chat.isStreaming]);

  if (!open) return null;
  const primary = config?.primary_color ?? "#4f46e5";

  return (
    <div
      className="spw-window"
      role="dialog"
      aria-label="Chat with our assistant"
      style={{ borderColor: primary }}
    >
      <div className="spw-header" style={{ background: primary }}>
        <div>
          <p className="spw-agent-name">{config?.agent_name ?? "Assistant"}</p>
          <p className="spw-store-name">{config?.store_name}</p>
        </div>
        <button className="spw-close" aria-label="Close chat" onClick={onClose}>
          ×
        </button>
      </div>

      <div className="spw-messages">
        {chat.messages.map((m: ChatMessage) => (
          <div key={m.id} className={`spw-bubble spw-${m.role}`}>
            <p>{m.content || "…"}</p>
            {m.role === "assistant" && m.required_details?.length ? (
              <form
                className="spw-details-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  submitDetails(m, m.required_details!);
                }}
              >
                {m.required_details.map((f) => (
                  <label key={f.key} className="spw-detail-field">
                    <span>{f.label}</span>
                    <input
                      type={f.type}
                      placeholder={f.placeholder}
                      value={drafts[m.id]?.[f.key] ?? ""}
                      onChange={(e) =>
                        setDrafts((prev) => ({
                          ...prev,
                          [m.id]: { ...prev[m.id], [f.key]: e.target.value },
                        }))
                      }
                      disabled={chat.isStreaming}
                    />
                  </label>
                ))}
                <button
                  type="submit"
                  style={{ background: primary }}
                  disabled={chat.isStreaming}
                >
                  Submit
                </button>
              </form>
            ) : null}
            {m.role === "assistant" && m.suggestions?.length && !chat.isStreaming ? (
              (() => {
                const all: Suggestion[] = m.suggestions;
                const actions = all.filter((s) => s.type === "action");
                const prompts = all.filter((s) => s.type !== "action");
                return (
                  <>
                    <SuggestedActions
                      actions={actions}
                      color={primary}
                      disabled={chat.isStreaming}
                      on_select={selectSuggestion}
                    />
                    <SuggestedPrompts
                      suggestions={prompts}
                      color={primary}
                      disabled={chat.isStreaming}
                      on_select={selectSuggestion}
                    />
                  </>
                );
              })()
            ) : null}
            {m.role === "assistant" && m.content && m.id !== "welcome" ? (
              <div className="spw-feedback">
                <button
                  aria-label="Helpful"
                  className={m.rating === 1 ? "spw-rated" : ""}
                  onClick={() => void chat.rate(m.id, 1)}
                  disabled={m.rating != null}
                >
                  👍
                </button>
                <button
                  aria-label="Not helpful"
                  className={m.rating === -1 ? "spw-rated" : ""}
                  onClick={() => void chat.rate(m.id, -1)}
                  disabled={m.rating != null}
                >
                  👎
                </button>
              </div>
            ) : null}
          </div>
        ))}
        {chat.isStreaming ? <div className="spw-typing">…</div> : null}
        {chat.error ? <div className="spw-error">{chat.error}</div> : null}
        <div ref={endRef} />
      </div>

      <form
        className="spw-input"
        onSubmit={(e) => {
          e.preventDefault();
          void chat.send(input);
          setInput("");
        }}
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type a message…"
          aria-label="Type a message"
          disabled={chat.isStreaming}
        />
        <button
          type="submit"
          style={{ background: primary }}
          disabled={!input.trim() || chat.isStreaming}
          aria-label="Send message"
        >
          Send
        </button>
      </form>
    </div>
  );
}
