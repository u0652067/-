"use client";
import { useEffect, useRef } from "react";
import { createChart, LineSeries, type IChartApi } from "lightweight-charts";
import { Empty } from "./ui";

export type Point = { date: string; total_equity: number | string };

/** Simulated equity after costs, one point per trading day, exactly as the backend recorded it. */
export function EquityChart({ points }: { points: Point[] }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current || points.length === 0) return;
    const chart: IChartApi = createChart(ref.current, {
      height: 260, autoSize: true,
      layout: { background: { color: "transparent" }, textColor: "#475569" },
      grid: { vertLines: { color: "#eef2f7" }, horzLines: { color: "#eef2f7" } },
      timeScale: { borderColor: "#e2e8f0" }, rightPriceScale: { borderColor: "#e2e8f0" },
      localization: { locale: "zh-TW", priceFormatter: (v: number) => Math.round(v).toLocaleString("zh-TW") },
    });
    const s = chart.addSeries(LineSeries, { color: "#2563eb", lineWidth: 2 });
    s.setData(points.map((p) => ({ time: String(p.date).slice(0, 10), value: Number(p.total_equity) })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [points]);
  if (points.length === 0) return <Empty />;
  return <div ref={ref} className="chart" data-testid="equity-chart" />;
}
