"use client";

import { useEffect, useRef, useState } from "react";

export type LiveTicker = {
  price: number;
  changePct: number;
  bid: number | null;
  ask: number | null;
  volumeQuote: number | null;
  updated: number;
};

export type LiveStatus = "connecting" | "connected" | "reconnecting" | "disconnected";

const WS_URL = "wss://stream.bybit.com/v5/public/spot";
const PING_INTERVAL_MS = 18000;

export function toBybitSymbol(symbol: string): string {
  return symbol.replace("/", "").toUpperCase();
}

export function useLivePrices(symbols: string[]) {
  const key = symbols.map(toBybitSymbol).sort().join(",");
  const [tickers, setTickers] = useState<Record<string, LiveTicker>>({});
  const [status, setStatus] = useState<LiveStatus>("connecting");
  const statusRef = useRef(status);
  statusRef.current = status;

  useEffect(() => {
    if (typeof window === "undefined" || symbols.length === 0) return;
    let ws: WebSocket | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let closed = false;
    let retry = 0;

    function connect() {
      if (closed) return;
      setStatus(statusRef.current === "connected" ? "reconnecting" : "connecting");
      try {
        ws = new WebSocket(WS_URL);
      } catch {
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        retry = 0;
        setStatus("connected");
        ws?.send(JSON.stringify({ op: "subscribe", args: symbols.map((s) => `tickers.${toBybitSymbol(s)}`) }));
        if (pingTimer) clearInterval(pingTimer);
        pingTimer = setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ op: "ping" }));
          }
        }, PING_INTERVAL_MS);
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.op === "pong" || msg.op === "ping") return;
          if (!msg.topic?.startsWith("tickers.") || !msg.data) return;
          const d = msg.data;
          const symbol = `${d.symbol.slice(0, -4)}/USDT`;
          const price = parseFloat(d.lastPrice);
          if (Number.isNaN(price)) return;
          const changePct = d.price24hPcnt !== undefined ? parseFloat(d.price24hPcnt) * 100 : 0;
          setTickers((prev) => ({
            ...prev,
            [symbol]: {
              price,
              changePct,
              bid: d.bid1Price ? parseFloat(d.bid1Price) : prev[symbol]?.bid ?? null,
              ask: d.ask1Price ? parseFloat(d.ask1Price) : prev[symbol]?.ask ?? null,
              volumeQuote: d.turnover24h ? parseFloat(d.turnover24h) : prev[symbol]?.volumeQuote ?? null,
              updated: Date.now(),
            },
          }));
        } catch {
          /* ignore malformed frames */
        }
      };

      ws.onerror = () => ws?.close();
      ws.onclose = () => {
        if (pingTimer) clearInterval(pingTimer);
        if (closed) return;
        setStatus("reconnecting");
        scheduleReconnect();
      };
    }

    function scheduleReconnect() {
      if (closed) return;
      const delay = Math.min(1000 * 2 ** retry, 15000);
      retry += 1;
      reconnectTimer = setTimeout(connect, delay);
    }

    connect();
    return () => {
      closed = true;
      if (pingTimer) clearInterval(pingTimer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return { tickers, status };
}
