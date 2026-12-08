/** Widget transport — talks only to the public /api/v1/widget API. */

import type { ChatMessage, RequiredDetail, Suggestion, TurnMeta, WidgetConfig } from "@/types";

export class WidgetError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "WidgetError";
    this.status = status;
  }
}

export class WidgetApi {
  constructor(
    private readonly apiBase: string,
    private readonly apiKey: string,
  ) {}

  private headers(extra: Record<string, string> = {}): Record<string, string> {
    return { "Content-Type": "application/json", "X-Widget-Key": this.apiKey, ...extra };
  }

  async config(): Promise<WidgetConfig> {
    const resp = await fetch(`${this.apiBase}/api/v1/widget/config`, {
      headers: this.headers(),
    });
    if (!resp.ok) throw new WidgetError("Widget is unavailable.", resp.status);
    return (await resp.json()) as WidgetConfig;
  }

  async history(sessionId: string): Promise<ChatMessage[]> {
    const resp = await fetch(
      `${this.apiBase}/api/v1/widget/conversations/${encodeURIComponent(sessionId)}`,
      { headers: this.headers() },
    );
    if (!resp.ok) return [];
    const body = (await resp.json()) as { messages: ChatMessage[] };
    return body.messages ?? [];
  }

  /**
   * Send a message and consume the SSE stream.
   * Callbacks: onMeta (after routing), onDelta (content chunks), done → TurnMeta.
   */
  async chat(
    sessionId: string,
    message: string,
    callbacks: {
      onMeta?: (meta: { intent: string | null; agent_key: string | null }) => void;
      onDelta?: (text: string) => void;
    },
    details?: Record<string, string>,
  ): Promise<TurnMeta> {
    const resp = await fetch(`${this.apiBase}/api/v1/widget/chat`, {
      method: "POST",
      headers: this.headers(),
      body: JSON.stringify({
        session_id: sessionId,
        message,
        ...(details ? { details } : {}),
      }),
    });
    if (!resp.ok || !resp.body) {
      let detail = "Chat is unavailable right now.";
      try {
        const body = (await resp.json()) as { error?: { message?: string } };
        if (body.error?.message) detail = body.error.message;
      } catch {
        /* non-JSON */
      }
      throw new WidgetError(detail, resp.status);
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let meta: TurnMeta = {
      intent: null,
      agent_key: null,
      escalated: false,
      citations: [],
      message_id: null,
      required_details: [],
      suggestions: [],
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\n\n");
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        const eventLine = frame.split("\n").find((l) => l.startsWith("event: "));
        const dataLine = frame.split("\n").find((l) => l.startsWith("data: "));
        if (!eventLine || !dataLine) continue;
        const event = eventLine.slice(7).trim();
        const payload = JSON.parse(dataLine.slice(6));
        if (event === "meta") {
          callbacks.onMeta?.(payload);
        } else if (event === "delta") {
          callbacks.onDelta?.(payload.text);
        } else if (event === "done") {
          meta = {
            intent: meta.intent,
            agent_key: meta.agent_key,
            escalated: Boolean(payload.escalated),
            citations: payload.citations ?? [],
            message_id: payload.message_id,
            required_details: (payload.required_details ?? []) as RequiredDetail[],
            suggestions: (payload.suggestions ?? []) as Suggestion[],
          };
        } else if (event === "error") {
          throw new WidgetError(payload.message ?? "Request blocked.", 400);
        }
      }
    }
    return meta;
  }

  async feedback(
    sessionId: string,
    messageId: string | null,
    rating: number,
    comment?: string,
  ): Promise<void> {
    const resp = await fetch(`${this.apiBase}/api/v1/widget/feedback`, {
      method: "POST",
      headers: this.headers(),
      body: JSON.stringify({
        session_id: sessionId,
        message_id: messageId,
        rating,
        comment,
      }),
    });
    if (!resp.ok) throw new WidgetError("Feedback failed.", resp.status);
  }
}
