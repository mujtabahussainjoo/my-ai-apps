import { describe, expect, it, vi } from "vitest";

import { WidgetApi } from "@/services/widget-api";

function sseResponse(frames: string[], init?: ResponseInit): Response {
  const body = frames.map((f) => `${f}\n\n`).join("");
  return new Response(body, {
    headers: { "Content-Type": "text/event-stream" },
    ...init,
  });
}

describe("WidgetApi", () => {
  it("parses the SSE stream into meta + deltas + done", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        sseResponse([
          'event: meta\ndata: {"intent":"order","agent_key":"order_agent"}',
          'event: delta\ndata: {"text":"Here are"}',
          'event: delta\ndata: {"text":" your orders"}',
          'event: done\ndata: {"message_id":"m1","conversation_id":"c1","escalated":false,"citations":[]}',
        ]),
      ),
    );
    const api = new WidgetApi("http://x", "wpk_k");
    const deltas: string[] = [];
    let metaEvent: { intent: string | null } | null = null;
    const meta = await api.chat("sess", "hi", {
      onDelta: (t) => deltas.push(t),
      onMeta: (m) => {
        metaEvent = m;
      },
    });
    expect(metaEvent).toEqual({ intent: "order", agent_key: "order_agent" });
    expect(deltas).toEqual(["Here are", " your orders"]);
    expect(meta.message_id).toBe("m1");
  });

  it("throws a WidgetError on error events", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        sseResponse(['event: error\ndata: {"code":"guardrail_blocked","message":"blocked"}']),
      ),
    );
    const api = new WidgetApi("http://x", "wpk_k");
    await expect(api.chat("sess", "hi", {})).rejects.toThrow("blocked");
  });

  it("throws on non-ok HTTP responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ error: { message: "Unknown widget key." } }), {
          status: 401,
        }),
      ),
    );
    const api = new WidgetApi("http://x", "wpk_bad");
    await expect(api.config()).rejects.toThrow();
  });

  it("returns [] for history when the API is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 500 })));
    const api = new WidgetApi("http://x", "wpk_k");
    expect(await api.history("s1")).toEqual([]);
  });
});

describe("WidgetApi details", () => {
  it("sends the structured details payload when provided", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      sseResponse(['event: done\ndata: {"message_id":"m1","required_details":[]}']),
    );
    vi.stubGlobal("fetch", fetchMock);
    const api = new WidgetApi("http://x", "wpk_k");
    await api.chat("sess", "Here are my details", {}, { name: "Mujtaba", email: "m@example.io" });
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.details).toEqual({ name: "Mujtaba", email: "m@example.io" });
  });

  it("omits the details field for normal messages", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      sseResponse(['event: done\ndata: {"message_id":"m1","required_details":[]}']),
    );
    vi.stubGlobal("fetch", fetchMock);
    const api = new WidgetApi("http://x", "wpk_k");
    await api.chat("sess", "hello", {});
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.details).toBeUndefined();
  });

  it("parses required_details from the done event", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        sseResponse([
          'event: done\ndata: {"message_id":"m1","required_details":[{"key":"email","label":"Email","type":"email","placeholder":"you@example.com","required":true}]}',
        ]),
      ),
    );
    const api = new WidgetApi("http://x", "wpk_k");
    const meta = await api.chat("sess", "where is my order", {});
    expect(meta.required_details).toHaveLength(1);
    expect(meta.required_details[0].key).toBe("email");
  });
});

describe("WidgetApi suggestions", () => {
  it("parses structured quick-reply suggestions from the done event", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        sseResponse([
          'event: done\ndata: {"message_id":"m1","required_details":[],"suggestions":[{"label":"Create a support ticket","type":"action","intent":"create_ticket"}]}',
        ]),
      ),
    );
    const api = new WidgetApi("http://x", "wpk_k");
    const meta = await api.chat("sess", "where is my order", {});
    expect(meta.suggestions).toEqual([
      { label: "Create a support ticket", type: "action", intent: "create_ticket" },
    ]);
  });
});
