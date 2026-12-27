"use client";

import { ReactNode } from "react";
import { fmtInr, fmtUsd, useDisplayCurrency, useUsdInr } from "@/lib/fx";
import { useLivePrices } from "@/lib/useLivePrices";

export function fmt(value: string | number | null | undefined, digits = 2): string {
  if (value === null || value === undefined) return "-";
  const num = typeof value === "string" ? parseFloat(value) : value;
  if (isNaN(num)) return "-";
  if (Math.abs(num) >= 1000) return num.toLocaleString("en-US", { maximumFractionDigits: 2 });
  return num.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits > 0 ? Math.min(digits, 2) : 0 });
}

export function fmtCompact(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "-";
  const num = typeof value === "string" ? parseFloat(value) : value;
  if (isNaN(num)) return "-";
  if (Math.abs(num) >= 1e9) return `$${(num / 1e9).toFixed(2)}B`;
  if (Math.abs(num) >= 1e6) return `$${(num / 1e6).toFixed(2)}M`;
  if (Math.abs(num) >= 1e3) return `$${(num / 1e3).toFixed(1)}K`;
  return `$${num.toFixed(2)}`;
}

export function fmtPrice(value: string | null | undefined): string {
  if (!value) return "-";
  const num = parseFloat(value);
  if (isNaN(num)) return "-";
  if (num >= 1000) return num.toLocaleString("en-US", { maximumFractionDigits: 2 });
  if (num >= 1) return num.toFixed(4);
  return num.toPrecision(6);
}

export function Card({ title, hint, children, className = "", actions }: { title?: string; hint?: string; children: ReactNode; className?: string; actions?: ReactNode }) {
  return (
    <div className={`rounded-lg border border-[#232c3d] bg-[#111721] ${className}`}>
      {title && (
        <div className="flex items-center justify-between border-b border-[#232c3d] px-4 py-3">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold text-[#8b98ad] uppercase tracking-wide">
            {title}
            {hint && <Hint text={hint} />}
          </h3>
          {actions}
        </div>
      )}
      <div className="p-4">{children}</div>
    </div>
  );
}

export function Hint({ text }: { text: string }) {
  return (
    <span className="group relative inline-flex cursor-help items-center align-middle">
      <span className="flex h-4 w-4 items-center justify-center rounded-full border border-[#3b4a63] text-[10px] font-bold leading-none text-[#8b98ad] transition group-hover:border-blue-400 group-hover:text-blue-400">
        ?
      </span>
      <span className="pointer-events-none absolute left-1/2 top-full z-50 mt-2 hidden w-64 -translate-x-1/2 rounded border border-[#2c3648] bg-[#171e2b] p-2.5 text-xs font-normal normal-case leading-relaxed text-[#c6d0dd] shadow-lg group-hover:block">
        {text}
      </span>
    </span>
  );
}

export function Stat({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: string; tone?: "green" | "red" | "neutral" }) {
  const toneClass = tone === "green" ? "text-green-500" : tone === "red" ? "text-red-500" : "text-[#e2e8f0]";
  return (
    <div className="rounded-lg border border-[#232c3d] bg-[#111721] p-4">
      <div className="text-xs uppercase tracking-wide text-[#8b98ad]">{label}</div>
      <div className={`mt-1 text-xl font-semibold ${toneClass}`}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-[#8b98ad]">{sub}</div>}
    </div>
  );
}

export function Badge({ text, tone }: { text: string; tone?: "green" | "red" | "yellow" | "blue" | "gray" }) {
  const colors: Record<string, string> = {
    green: "bg-green-500/10 text-green-500 border-green-500/30",
    red: "bg-red-500/10 text-red-500 border-red-500/30",
    yellow: "bg-yellow-500/10 text-yellow-500 border-yellow-500/30",
    blue: "bg-blue-500/10 text-blue-400 border-blue-500/30",
    gray: "bg-gray-500/10 text-gray-400 border-gray-500/30",
  };
  const autoTone =
    tone ||
    (/STRONG_BUY|BUY|filled|take_profit|verified|completed|active|uptrend/.test(text)
      ? "green"
      : /AVOID|EXIT|rejected|failed|stop_loss|breakdown|downtrend|cancelled/.test(text)
        ? "red"
        : /WAIT|HOLD|pending|partially|running|range/.test(text)
          ? "yellow"
          : "gray");
  return <span className={`inline-block rounded border px-1.5 py-0.5 text-xs font-medium ${colors[autoTone]}`}>{text.replace(/_/g, " ")}</span>;
}

export function Button({ children, onClick, variant = "primary", disabled, type = "button", className = "" }: {
  children: ReactNode;
  onClick?: () => void;
  variant?: "primary" | "danger" | "ghost" | "success";
  disabled?: boolean;
  type?: "button" | "submit";
  className?: string;
}) {
  const variants = {
    primary: "bg-blue-600 hover:bg-blue-700 text-white",
    danger: "bg-red-600 hover:bg-red-700 text-white",
    success: "bg-green-600 hover:bg-green-700 text-white",
    ghost: "bg-transparent border border-[#232c3d] hover:border-[#3b82f6] text-[#8b98ad] hover:text-white",
  };
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`rounded px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${variants[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={`rounded px-3 py-1.5 text-sm w-full ${props.className || ""}`} />;
}

export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={`rounded px-3 py-1.5 text-sm w-full ${props.className || ""}`} />;
}

export function ErrorNote({ message }: { message?: string | null }) {
  if (!message) return null;
  return <div className="rounded border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-400">{message}</div>;
}

export function Spinner() {
  return <div className="py-10 text-center text-sm text-[#8b98ad]">Loading…</div>;
}

export function Empty({ message }: { message: string }) {
  return <div className="py-10 text-center text-sm text-[#8b98ad]">{message}</div>;
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-[#232c3d] text-left text-xs uppercase tracking-wide text-[#8b98ad]">
            {head.map((h) => (
              <th key={h} className="px-3 py-2 font-medium whitespace-nowrap">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-[#8b98ad]">{subtitle}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Money({ value, className = "", compact = false }: { value: string | number | null | undefined; className?: string; compact?: boolean }) {
  const [currency] = useDisplayCurrency();
  const rate = useUsdInr();
  if (value === null || value === undefined || value === "") return <span className={className}>-</span>;
  const primary = currency === "inr" ? fmtInr(value, rate) : fmtUsd(value);
  const secondary = currency === "inr" ? fmtUsd(value) : fmtInr(value, rate);
  const primaryLabel = currency === "inr" ? "INR" : "USD";
  const secondaryLabel = currency === "inr" ? "USD" : "INR";
  return (
    <span className={className}>
      <span className={compact ? "" : "block"}>{primary}</span>
      {secondary && !compact && (
        <span className="block text-xs text-[#8b98ad]">
          {secondary} {secondaryLabel}
        </span>
      )}
      {!secondary && compact && <span className="text-xs text-[#8b98ad]"> {primaryLabel}</span>}
    </span>
  );
}

export function CurrencyToggle() {
  const [currency, setCurrency] = useDisplayCurrency();
  return (
    <div className="inline-flex overflow-hidden rounded border border-[#232c3d] text-xs">
      {(["usd", "inr"] as const).map((c) => (
        <button
          key={c}
          onClick={() => setCurrency(c)}
          className={`px-2 py-1 transition ${currency === c ? "bg-blue-600/20 text-blue-400" : "text-[#8b98ad] hover:text-white"}`}
        >
          {c.toUpperCase()}
        </button>
      ))}
    </div>
  );
}

const LIVE_DEFAULTS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "LINK/USDT", "ADA/USDT"];

export function LivePriceBar({ symbols = LIVE_DEFAULTS }: { symbols?: string[] }) {
  const { tickers, status } = useLivePrices(symbols);
  const statusColor = status === "connected" ? "bg-green-500" : status === "reconnecting" ? "bg-yellow-500" : "bg-red-500";
  return (
    <div className="mb-4 flex flex-wrap items-center gap-3 rounded-lg border border-[#232c3d] bg-[#111721] px-4 py-2.5">
      <span className="flex items-center gap-1.5 text-xs text-[#8b98ad]">
        <span className={`inline-block h-2 w-2 animate-pulse rounded-full ${statusColor}`} />
        {status === "connected" ? "LIVE" : status}
      </span>
      {symbols.map((symbol) => {
        const t = tickers[symbol];
        return (
          <span key={symbol} className="flex items-baseline gap-1.5 text-sm">
            <span className="text-xs text-[#8b98ad]">{symbol.replace("/USDT", "")}</span>
            {t ? (
              <>
                <span className={t.changePct >= 0 ? "text-green-400" : "text-red-400"}>{fmtPrice(String(t.price))}</span>
                <span className={`text-[11px] ${t.changePct >= 0 ? "text-green-500" : "text-red-500"}`}>
                  {t.changePct >= 0 ? "+" : ""}{t.changePct.toFixed(2)}%
                </span>
              </>
            ) : (
              <span className="text-[#5b687c]">…</span>
            )}
          </span>
        );
      })}
    </div>
  );
}
