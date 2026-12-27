"use client";

import { useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Badge, Button, Card, Empty, ErrorNote, Input, PageHeader, Select, Spinner, Table, fmt } from "@/components/ui";
import type { LiveStatus } from "@/lib/types";

export default function ExchangesPage() {
  const { data: status, mutate: mutateStatus } = useSWR<LiveStatus>("/api/v1/live/status", api, { refreshInterval: 60000 });
  const [exchangeId, setExchangeId] = useState("binance");
  const [label, setLabel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function addConnection() {
    setErr(null);
    setMsg(null);
    setBusy(true);
    try {
      await api("/api/v1/live/connections", {
        method: "POST",
        body: JSON.stringify({ exchange_id: exchangeId, label: label || "main", api_key: apiKey, api_secret: apiSecret, passphrase: passphrase || null }),
      });
      setMsg("Connection stored (encrypted at rest). Run verify to test it.");
      setApiKey("");
      setApiSecret("");
      setPassphrase("");
      mutateStatus();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to save connection");
    } finally {
      setBusy(false);
    }
  }

  async function verify(id: string) {
    setErr(null);
    setMsg(null);
    try {
      const res = await api<{ verified: boolean; usdt_balance?: number; error?: string }>(`/api/v1/live/connections/${id}/verify`, { method: "POST" });
      setMsg(res.verified ? `Verified. USDT balance: ${fmt(res.usdt_balance ?? 0)}` : `Verification failed: ${res.error}`);
      mutateStatus();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Verify failed");
    }
  }

  async function remove(id: string) {
    await api(`/api/v1/live/connections/${id}`, { method: "DELETE" });
    mutateStatus();
  }

  return (
    <div>
      <PageHeader title="Exchange Integrations" subtitle="API keys for live spot trading — read + spot trade permissions only" />
      <ErrorNote message={err} />
      {msg && <div className="mb-4 rounded border border-blue-500/30 bg-blue-500/10 px-3 py-2 text-sm text-blue-300">{msg}</div>}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Add exchange connection">
          <div className="space-y-3">
            <div>
              <label className="mb-1 block text-xs text-[#8b98ad]">Exchange</label>
              <Select value={exchangeId} onChange={(e) => setExchangeId(e.target.value)}>
                {["binance", "bybit", "gate", "mexc", "binanceus", "htx", "kraken", "coinbase"].map((x) => (
                  <option key={x} value={x}>{x}</option>
                ))}
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-[#8b98ad]">Label</label>
              <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="main account" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[#8b98ad]">API key</label>
              <Input value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="from exchange settings" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[#8b98ad]">API secret</label>
              <Input type="password" value={apiSecret} onChange={(e) => setApiSecret(e.target.value)} />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[#8b98ad]">Passphrase (if required)</label>
              <Input type="password" value={passphrase} onChange={(e) => setPassphrase(e.target.value)} />
            </div>
            <Button onClick={addConnection} disabled={busy || !apiKey || !apiSecret}>
              {busy ? "Saving…" : "Save connection (encrypted)"}
            </Button>
            <p className="text-[11px] text-[#5b687c]">
              On the exchange, create a key with <strong>read</strong> and <strong>spot trade</strong> permissions only. Never grant
              withdrawal permissions. Secrets are encrypted with the server key and never sent back to the browser.
            </p>
          </div>
        </Card>

        <Card title="Connections">
          {!status ? (
            <Spinner />
          ) : status.connections.length === 0 ? (
            <Empty message="No exchange connections configured" />
          ) : (
            <Table head={["Exchange", "Label", "Status", "Checked", "Actions"]}>
              {status.connections.map((c) => (
                <tr key={c.id} className="border-b border-[#1a2231]">
                  <td className="px-3 py-2">{c.exchange_id}</td>
                  <td className="px-3 py-2">{c.label}</td>
                  <td className="px-3 py-2"><Badge text={c.status} /></td>
                  <td className="px-3 py-2 text-xs">{c.last_checked_at ? new Date(c.last_checked_at).toLocaleString() : "never"}</td>
                  <td className="px-3 py-2">
                    <div className="flex gap-2">
                      <button className="text-xs text-blue-400" onClick={() => verify(c.id)}>
                        verify
                      </button>
                      <button className="text-xs text-red-400" onClick={() => remove(c.id)}>
                        delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </Table>
          )}
          <p className="mt-3 text-xs text-[#5b687c]">
            Permissions note: {status?.connections[0]?.permissions_note ?? "spot trade + read only; withdrawals must be disabled"}
          </p>
        </Card>
      </div>
    </div>
  );
}
