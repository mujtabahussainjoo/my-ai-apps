"use client";

import { useEffect, useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { Card, Empty, PageHeader, Select } from "@/components/ui";
import PriceChart from "@/components/PriceChart";
import type { Candle, PairRow } from "@/lib/types";

const TIMEFRAMES = ["15m", "1h", "4h", "1d"];

export default function ChartsPage() {
  const { data: pairs } = useSWR<PairRow[]>("/api/v1/markets/pairs?limit=250", api);
  const [symbol, setSymbol] = useState("");
  const [timeframe, setTimeframe] = useState("4h");
  const { data: candles } = useSWR<Candle[]>(
    symbol ? `/api/v1/markets/pairs/${symbol}/candles?timeframe=${timeframe}&limit=300` : null,
    api,
    { refreshInterval: 60000 }
  );

  useEffect(() => {
    if (!symbol && pairs && pairs.length > 0) setSymbol(pairs[0].pair_id);
  }, [pairs, symbol]);

  return (
    <div>
      <PageHeader title="Interactive Charts" subtitle="Candlesticks with EMA 21/50/200 and volume" />
      <Card>
        <div className="mb-3 flex flex-wrap gap-2">
          <Select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="w-56">
            {(pairs ?? []).slice(0, 250).map((p) => (
              <option key={p.pair_id} value={p.pair_id}>
                {p.symbol}
              </option>
            ))}
          </Select>
          <Select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} className="w-28">
            {TIMEFRAMES.map((tf) => (
              <option key={tf} value={tf}>
                {tf}
              </option>
            ))}
          </Select>
        </div>
        {candles && candles.length > 0 ? (
          <PriceChart candles={candles} height={480} />
        ) : (
          <Empty message="No candles stored for this pair/timeframe yet — sync market data from the Scanner" />
        )}
      </Card>
    </div>
  );
}
