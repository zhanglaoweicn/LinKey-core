"use client";

import { useEffect, useState } from "react";
import type { Chart } from "chart.js";
import TutorSpeakButton from "@/components/tutor/TutorSpeakButton";

type Point = { label: string; value: number | null };
export function chartPoints(chart: Chart): Point[] {
  if (!chart.config || !chart.data) return [];
  const { labels, datasets } = chart.data;
  if (!["bar", "line"].includes(String("type" in chart.config ? chart.config.type : ""))
      || !Array.isArray(labels) || labels.length < 2 || labels.length > 36
      || datasets?.length !== 1 || datasets[0].data?.length !== labels.length
      || !labels.every(l => (typeof l === "string" || typeof l === "number") && String(l).trim())
      || new Set(labels.map(l => String(l).trim())).size !== labels.length
      || !datasets[0].data.every(v => v === null || (typeof v === "number" && Number.isFinite(v)))) return [];
  return labels.map((l, i) => ({ label: String(l).trim(), value: datasets[0].data[i] as number | null }));
}

export default function ChartGuide({ chart }: { chart: Chart }) {
  const [index, setIndex] = useState(-1);
  const points = chart.canvas ? chartPoints(chart) : [];
  const point = points[index];
  const known = points.filter(p => p.value !== null);
  const max = Math.max(...known.map(p => p.value as number));
  const peaks = known.filter(p => p.value === max);
  const summary = index === points.length;
  const name = String(chart.data?.datasets?.[0]?.label || "数值");
  useEffect(() => {
    if (index < 0 || !chart.canvas) return;
    const active = points.flatMap((p,i) => p.value !== null && (summary ? p.value === max : i === index)
      ? [{datasetIndex: 0,index:i}] : []);
    const highlight = () => {
      if (!chart.ctx) return;
      const first = active[0];
      const element = first && chart.getDatasetMeta(0).data[first.index];
      const pos = {x:element?.x ?? 0, y:element?.y ?? 0};
      chart.tooltip?.setActiveElements(active,pos);
      chart.setActiveElements(active);
      chart.update("none");
    };
    highlight();
    const canvas = chart.canvas;
    canvas.addEventListener("mouseleave",highlight);
    return () => {
      canvas.removeEventListener("mouseleave",highlight);
      if (chart.ctx) {
        chart.tooltip?.setActiveElements([],{x:0,y:0});
        chart.setActiveElements([]);
        chart.update("none");
      }
    };
  }, [chart,index]); // The owning renderer replaces the chart when its data changes.
  if (known.length < 2) return null;
  const last = points[index - 1];
  const trend = chart.config && "type" in chart.config && chart.config.type === "line"
    && last && last.value !== null && point?.value != null
    ? point.value === last.value ? "与上一项相同。" : "比上一项" + (point.value > last.value ? "高。" : "低。") : "";
  const text = summary
    ? "在已知数据中，" + peaks.map(p => p.label).join("、") + (peaks.length > 1 ? "并列" : "") + "最高，" + name + "为" + max + "。"
    : point ? point.label + (point.value === null ? "没有记录，不能当作零。" : "，" + name + "为" + point.value + "。" + trend)
    : "先看图例和单位。猜一猜，哪一项的数值最高？";
  return <section aria-label="分步读图" className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-left text-sm text-slate-800">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <strong className="text-teal-800">{index < 0 ? "读图挑战" : summary ? "核对预测" : "读图 " + (index+1) + " / " + points.length}</strong>
      <TutorSpeakButton key={index} text={text} label="朗读这一步"/>
    </div>
    <p className="my-2 break-words" aria-live="polite">{text}</p>
    <div className="flex flex-wrap gap-2">
      {index >= 0 && <button type="button" className="rounded-lg border px-3 py-1.5" onClick={()=>setIndex(index-1)}>上一步</button>}
      <button type="button" className="rounded-lg bg-teal-700 px-3 py-1.5 text-white" onClick={()=>setIndex(summary ? -1 : index+1)}>
        {index < 0 ? "逐项读图" : summary ? "再试一次" : index === points.length-1 ? "核对预测" : "下一项"}
      </button>
      {index >= 0 && !summary && <button type="button" className="px-2" onClick={()=>setIndex(-1)}>退出读图</button>}
    </div>
  </section>;
}
