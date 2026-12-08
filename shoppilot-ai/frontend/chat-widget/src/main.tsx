/** Entry point: <script src="widget.js" data-widget-key data-api-base> */
import { createRoot } from "react-dom/client";
import { createElement } from "react";

import { WidgetRoot } from "@/components/widget-root";
import "./styles/chat.css";

function mount() {
  const script =
    document.currentScript ??
    (document.querySelector("script[data-widget-key]") as HTMLScriptElement | null);
  if (!script) {
    console.error("[ShopPilot] widget script must carry data-widget-key");
    return;
  }
  const apiKey = script.getAttribute("data-widget-key") ?? "";
  const apiBase = script.getAttribute("data-api-base") ?? window.location.origin;
  if (!apiKey.startsWith("wpk_")) {
    console.error("[ShopPilot] data-widget-key must be a wpk_ key from the dashboard");
    return;
  }
  const host = document.createElement("div");
  host.id = "shoppilot-widget-root";
  document.body.appendChild(host);
  createRoot(host).render(createElement(WidgetRoot, { init: { apiKey, apiBase } }));
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", mount);
} else {
  mount();
}

export { WidgetRoot };
