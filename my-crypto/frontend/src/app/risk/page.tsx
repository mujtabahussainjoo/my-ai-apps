"use client";

import { useEffect, useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Button, Card, ErrorNote, Input, PageHeader, Spinner, fmt } from "@/components/ui";
import type { RiskSettings } from "@/lib/types";

const FIELDS: { key: keyof RiskSettings; label: string; hint: string }[] = [
  { key: "risk_per_trade_pct", label: "Risk per trade (% of equity)", hint: "Default 0.5% — position sized so a stop-out loses this much" },
  { key: "max_open_risk_pct", label: "Max total open risk (%)", hint: "Default 2% — sum of open stop distances vs equity" },
  { key: "max_daily_trades", label: "Max trades per day", hint: "Circuit breaker for overtrading" },
  { key: "max_portfolio_exposure_pct", label: "Max portfolio exposure (%)", hint: "Total position value vs equity" },
  { key: "min_confidence_watchlist", label: "Min confidence for watchlist", hint: "Below: no trade; 60-69: watchlist" },
  { key: "min_confidence_trade", label: "Min confidence to trade", hint: "70-79: opportunity; 80+: high priority" },
  { key: "min_risk_reward_ratio", label: "Min risk/reward ratio", hint: "Recommendations below this are rejected" },
  { key: "slippage_bps", label: "Slippage assumption (bps)", hint: "Applied to every fill" },
  { key: "taker_fee_bps", label: "Taker fee (bps)", hint: "Exchange fee applied to every fill" },
];

export default function RiskSettingsPage() {
  const { data, mutate, isLoading } = useSWR<RiskSettings>("/api/v1/risk/settings", api);
  const [values, setValues] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (data) {
      const next: Record<string, string> = {};
      FIELDS.forEach((f) => {
        next[f.key as string] = String(data[f.key] ?? "");
      });
      setValues(next);
    }
  }, [data]);

  async function save() {
    setErr(null);
    setMsg(null);
    setBusy(true);
    try {
      const body: Record<string, string | number> = {};
      Object.entries(values).forEach(([k, v]) => {
        if (v !== "") body[k] = k === "max_daily_trades" ? parseInt(v, 10) : v;
      });
      await api("/api/v1/risk/settings", { method: "PUT", body: JSON.stringify(body) });
      setMsg("Risk settings saved. They apply to every future recommendation and demo order.");
      mutate();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader title="Risk Management Settings" subtitle="These limits are enforced by code — the AI cannot bypass them" />
      {isLoading ? (
        <Spinner />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="Risk parameters">
            <div className="space-y-3">
              {FIELDS.map((f) => (
                <div key={f.key as string}>
                  <label className="mb-1 block text-xs text-[#8b98ad]">{f.label}</label>
                  <Input
                    value={values[f.key as string] ?? ""}
                    onChange={(e) => setValues((prev) => ({ ...prev, [f.key as string]: e.target.value }))}
                  />
                  <p className="mt-0.5 text-[11px] text-[#5b687c]">{f.hint}</p>
                </div>
              ))}
              <ErrorNote message={err} />
              {msg && <div className="rounded border border-green-500/30 bg-green-500/10 px-3 py-2 text-sm text-green-400">{msg}</div>}
              <Button onClick={save} disabled={busy}>
                {busy ? "Saving…" : "Save settings"}
              </Button>
            </div>
          </Card>
          <Card title="How risk is enforced">
            <ul className="list-disc space-y-2 pl-5 text-sm text-[#8b98ad]">
              <li>Position size = (equity × risk per trade) ÷ stop distance — never the other way around.</li>
              <li>Stop-loss defaults to max(1.5×ATR, support level) below entry for spot longs.</li>
              <li>Targets are set at 1.5R and 2.5R; the minimum risk/reward gate rejects weaker setups.</li>
              <li>Open-risk cap and exposure cap block new positions before they are placed.</li>
              <li>Daily trade limit prevents overtrading in volatile sessions.</li>
              <li>Fees and slippage are deducted in every calculation.</li>
              <li>Live trading additionally requires: global flag, account activation, verified connection and a two-step confirmation.</li>
            </ul>
            <p className="mt-3 text-xs text-[#5b687c]">
              Current values: risk per trade {fmt(values.risk_per_trade_pct)}% · max open risk {fmt(values.max_open_risk_pct)}% ·
              min R/R {fmt(values.min_risk_reward_ratio)}
            </p>
          </Card>
        </div>
      )}
    </div>
  );
}
