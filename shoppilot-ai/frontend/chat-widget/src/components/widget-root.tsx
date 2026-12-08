/** Launcher + widget mount (the public entrypoint). */

import { useState } from "react";

import { ChatWindow } from "@/components/chat-window";
import { useChat } from "@/hooks/use-chat";
import { WidgetApi } from "@/services/widget-api";
import type { WidgetInit } from "@/types";

export function WidgetRoot({ init }: { init: WidgetInit }) {
  const [open, setOpen] = useState(false);
  const api = new WidgetApi(init.apiBase, init.apiKey);
  const chat = useChat(api);
  const primary = chat.config?.primary_color ?? "#4f46e5";

  return (
    <>
      <button
        className="spw-launcher"
        style={{ background: primary }}
        aria-label="Open chat"
        onClick={() => setOpen((v) => !v)}
      >
        {open ? "×" : "💬"}
      </button>
      <ChatWindow chat={chat} open={open} onClose={() => setOpen(false)} />
    </>
  );
}
