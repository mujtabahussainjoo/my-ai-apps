import useSWR from "swr";
import { useSyncExternalStore } from "react";
import { api } from "@/lib/api";
import { fmtPrice } from "@/components/ui";

export type FxRate = { base: string; quote: string; rate: number; source: string; fetched_at: string };

export type DisplayCurrency = "usd" | "inr";

const STORE_KEY = "display-currency";
const listeners = new Set<() => void>();

function readCurrency(): DisplayCurrency {
  if (typeof window === "undefined") return "usd";
  return (localStorage.getItem(STORE_KEY) as DisplayCurrency) || "usd";
}

export function getDisplayCurrency(): DisplayCurrency {
  return readCurrency();
}

export function setDisplayCurrency(value: DisplayCurrency) {
  localStorage.setItem(STORE_KEY, value);
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useDisplayCurrency(): [DisplayCurrency, (value: DisplayCurrency) => void] {
  const currency = useSyncExternalStore(subscribe, getDisplayCurrency, () => "usd" as DisplayCurrency);
  return [currency, setDisplayCurrency];
}

export function useUsdInr() {
  const { data } = useSWR<FxRate>("/api/v1/markets/fx-rate", api, {
    refreshInterval: 300000,
    revalidateOnFocus: false,
  });
  return data?.rate ?? null;
}

export function fmtUsd(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "";
  const num = parseFloat(String(value));
  if (Number.isNaN(num)) return "";
  return `$${fmtPrice(String(num))}`;
}

export function fmtInr(value: string | number | null | undefined, rate: number | null): string {
  if (value === null || value === undefined || rate === null) return "";
  const usd = parseFloat(String(value));
  if (Number.isNaN(usd)) return "";
  return `₹${fmtPrice(String(usd * rate))}`;
}
