"use client";

import { useEffect, useRef } from "react";
import {
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  createChart,
  type IChartApi,
  type UTCTimestamp,
} from "lightweight-charts";
import type { Candle } from "@/lib/types";

const COLORS = {
  up: "#22c55e",
  down: "#ef4444",
  ema21: "#3b82f6",
  ema50: "#eab308",
  ema200: "#a855f7",
  volumeUp: "rgba(34,197,94,0.4)",
  volumeDown: "rgba(239,68,68,0.4)",
};

function ema(values: number[], period: number): (number | null)[] {
  const k = 2 / (period + 1);
  const out: (number | null)[] = [];
  let prev: number | null = null;
  values.forEach((v, i) => {
    if (i < period - 1) {
      out.push(null);
      return;
    }
    if (prev === null) {
      const seed = values.slice(0, period).reduce((a, b) => a + b, 0) / period;
      prev = seed;
    } else {
      prev = v * k + prev * (1 - k);
    }
    out.push(prev);
  });
  return out;
}

export default function PriceChart({ candles, height = 420, showEMAs = true }: { candles: Candle[]; height?: number; showEMAs?: boolean }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);

  useEffect(() => {
    if (!containerRef.current || candles.length === 0) return;

    const chart = createChart(containerRef.current, {
      height,
      layout: { background: { color: "#111721" }, textColor: "#8b98ad" },
      grid: { vertLines: { color: "#1a2231" }, horzLines: { color: "#1a2231" } },
      timeScale: { timeVisible: true, borderColor: "#232c3d" },
      rightPriceScale: { borderColor: "#232c3d" },
      crosshair: { mode: 0 },
    });
    chartRef.current = chart;

    const candleData = candles.map((c) => ({
      time: (new Date(c.open_time).getTime() / 1000) as UTCTimestamp,
      open: parseFloat(c.open),
      high: parseFloat(c.high),
      low: parseFloat(c.low),
      close: parseFloat(c.close),
    }));
    const series = chart.addSeries(CandlestickSeries, {
      upColor: COLORS.up,
      downColor: COLORS.down,
      wickUpColor: COLORS.up,
      wickDownColor: COLORS.down,
      borderVisible: false,
    });
    series.setData(candleData);

    const volumeSeries = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "volume" });
    chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    volumeSeries.setData(
      candles.map((c, i) => ({
        time: candleData[i].time,
        value: parseFloat(c.volume),
        color: c.close >= c.open ? COLORS.volumeUp : COLORS.volumeDown,
      }))
    );

    if (showEMAs && candleData.length > 30) {
      const closes = candleData.map((c) => c.close);
      ([
        [21, COLORS.ema21],
        [50, COLORS.ema50],
        [200, COLORS.ema200],
      ] as const).forEach(([period, color]) => {
        const values = ema(closes, period);
        const line = chart.addSeries(LineSeries, { color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
        line.setData(
          candleData
            .map((c, i) => ({ time: c.time, value: values[i] }))
            .filter((p): p is { time: UTCTimestamp; value: number } => p.value !== null)
        );
      });
    }

    chart.timeScale().fitContent();

    const observer = new ResizeObserver(() => {
      if (containerRef.current) chart.applyOptions({ width: containerRef.current.clientWidth });
    });
    observer.observe(containerRef.current);

    return () => {
      observer.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [candles, height, showEMAs]);

  return <div ref={containerRef} className="w-full" />;
}
