"use client";

import useSWR from "swr";
import { api } from "@/lib/api";
import { Card, Empty, Hint, PageHeader, Spinner, Table, fmt } from "@/components/ui";

interface Meta {
  app_name: string;
  version: string;
  live_trading_enabled: boolean;
  exchange_id: string;
  scan_top_n: number;
  timeframes: string[];
  agent_analysis_interval_minutes: number;
  scanner_interval_minutes: number;
  demo_initial_balance: number;
  openai_configured: boolean;
}

type RiskSettings = {
  risk_per_trade_pct: string;
  max_open_risk_pct: string;
  max_daily_trades: number;
  max_portfolio_exposure_pct: string;
  min_confidence_watchlist: string;
  min_confidence_trade: string;
  min_risk_reward_ratio: string;
  slippage_bps: string;
  taker_fee_bps: string;
};

const RISK_HINTS: Record<string, string> = {
  "Risk per trade": "How much of your account can be risked on ONE trade. Example: with a 1% risk and a $10,000 account, the maximum possible loss on any single trade is $100. The system sizes every position to stay within this.",
  "Max open risk": "The total risk across ALL currently open trades. Example: with a 2% cap and 1% risk per trade, you can have at most 2 trades open at the same time.",
  "Max daily trades": "A hard limit on how many trades the AI may open per day, protecting you from over-trading in choppy markets.",
  "Max exposure": "The maximum share of your account that can be invested across all open positions at once. Example: 60% means at least 40% of the account stays in cash.",
  "Min confidence (watchlist)": "The AI scores each opportunity 0–100. Below this score it only watches — nothing is traded.",
  "Min confidence (trade)": "The AI only trades when its score is at least this high. Raise it to trade less but with higher conviction.",
  "Min risk/reward": "Minimum reward-to-risk ratio before a trade is allowed. Example: 1.5 means the potential profit must be at least 1.5x the potential loss.",
  Slippage: "Simulated cost of market movement between deciding and filling an order (basis points; 10 bps = 0.1%). Makes paper trading realistic.",
  "Taker fee": "Exchange trading fee charged on every simulated order (basis points; 10 bps = 0.1% of the order value).",
};

export default function SettingsPage() {
  const { data: meta, error: metaError } = useSWR<Meta>("/api/v1/meta", api);
  const { data: risk, error: riskError } = useSWR<RiskSettings>("/api/v1/risk/settings", api);

  return (
    <div>
      <PageHeader title="Application Settings" subtitle="What the platform is configured to do right now" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          title="Server configuration"
          hint="These are the platform-wide settings the backend is running with. They come from environment variables in the .env file — change them there and restart the backend to apply."
        >
          {!meta && !metaError ? (
            <Spinner />
          ) : metaError ? (
            <Empty message="Could not load configuration" />
          ) : (
            <Table head={["Setting", "Value"]}>
              {[
                ["App", meta!.app_name],
                ["Version", meta!.version],
                ["Primary exchange", meta!.exchange_id],
                ["Coins tracked (top N)", String(meta!.scan_top_n)],
                ["Analysis timeframes", meta!.timeframes.join(", ")],
                ["Market scan interval", `every ${meta!.scanner_interval_minutes} min`],
                ["AI analysis interval", `every ${meta!.agent_analysis_interval_minutes} min`],
                ["Demo starting balance", `$${fmt(meta!.demo_initial_balance)}`],
                ["AI language model", meta!.openai_configured ? "configured (OpenAI)" : "not configured — rules-based mode"],
                ["Live trading globally", meta!.live_trading_enabled ? "ENABLED (risky)" : "disabled (safe default)"],
              ].map(([k, v]) => (
                <tr key={k as string} className="border-b border-[#1a2231]">
                  <td className="px-3 py-1.5 text-[#8b98ad]">{k}</td>
                  <td className="px-3 py-1.5">{v}</td>
                </tr>
              ))}
            </Table>
          )}
          <p className="mt-3 text-[11px] text-[#5b687c]">
            Edit in .env (DATABASE_URL, OPENAI_API_KEY, EXCHANGE_ID, RISK_PER_TRADE_PCT, LIVE_TRADING_ENABLED, …) and restart the backend.
          </p>
        </Card>

        <Card
          title="Risk defaults (account-level)"
          hint="These guardrails decide how much the AI is allowed to trade and risk on your demo account. Hover the ? next to each parameter for a plain-language explanation."
        >
          {!risk && !riskError ? (
            <Spinner />
          ) : riskError ? (
            <Empty message="Could not load risk settings" />
          ) : (
            <Table head={["Parameter", "Value"]}>
              {[
                ["Risk per trade", `${fmt(risk!.risk_per_trade_pct)}%`],
                ["Max open risk", `${fmt(risk!.max_open_risk_pct)}%`],
                ["Max daily trades", String(risk!.max_daily_trades)],
                ["Max exposure", `${fmt(risk!.max_portfolio_exposure_pct)}%`],
                ["Min confidence (watchlist)", String(risk!.min_confidence_watchlist)],
                ["Min confidence (trade)", String(risk!.min_confidence_trade)],
                ["Min risk/reward", String(risk!.min_risk_reward_ratio)],
                ["Slippage", `${risk!.slippage_bps} bps`],
                ["Taker fee", `${risk!.taker_fee_bps} bps`],
              ].map(([k, v]) => (
                <tr key={k as string} className="border-b border-[#1a2231]">
                  <td className="px-3 py-1.5 text-[#8b98ad]">
                    <span className="inline-flex items-center gap-1.5">
                      {k}
                      <Hint text={RISK_HINTS[k as string] ?? ""} />
                    </span>
                  </td>
                  <td className="px-3 py-1.5">{v}</td>
                </tr>
              ))}
            </Table>
          )}
          <p className="mt-3 text-[11px] text-[#5b687c]">
            Edit these on the <a href="/risk" className="text-blue-400">Risk Management Settings</a> page.
          </p>
        </Card>

        <Card
          title="Background automation"
          hint="What runs automatically 24/7 without you doing anything. The AI pipeline (scan → analyze → decide → demo trade) repeats on a schedule."
        >
          <ul className="list-disc space-y-1 pl-5 text-sm text-[#8b98ad]">
            <li>Universe sync — every 6 hours</li>
            <li>Candle + indicator updates — every scanner interval</li>
            <li>Market snapshots — every cache window</li>
            <li>Market scan — every scanner interval</li>
            <li>Fundamentals refresh — every 12 hours</li>
            <li>AI analysis cycle — every analysis interval</li>
            <li>Demo stop-loss / take-profit checks — every minute</li>
            <li>Portfolio snapshots — every 5 minutes</li>
          </ul>
        </Card>

        <Card
          title="Safety model"
          hint="The hard-coded rules that keep the platform from doing anything dangerous with real money."
        >
          <ul className="list-disc space-y-1 pl-5 text-sm text-[#8b98ad]">
            <li>Spot only: no futures, options, perps, margin, leverage, shorting or lending.</li>
            <li>AI explains evidence; all prices, indicators and scores come from deterministic code.</li>
            <li>Every recommendation is stored — rejected signals included.</li>
            <li>Risk limits are enforced in code before any order.</li>
            <li>Live orders require: global flag + account activation + verified keys + two-step confirmation.</li>
            <li>External news and documents are treated as untrusted data with strict prompt isolation.</li>
          </ul>
        </Card>
      </div>
    </div>
  );
}
