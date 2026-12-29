"use client";

import FractionBars from "./FractionBars";
import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import { Code2, Copy, Check, ExternalLink, ImageIcon, Maximize2, RefreshCw, Sparkles, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Mermaid } from "@/components/Mermaid";
import { prepareIframeHtml } from "@/lib/iframe-html";
import { apiFetch, apiUrl } from "@/lib/api";
import {
  isManimResult,
  type VisualizeCanvasResult,
  type VisualizeResult,
} from "@/lib/visualize-types";
import katex from "katex";
import type {
  CircuitSpec,
  OpticsSpec,
  TreeSpec,
  ParticleSpec,
  PedigreeSpec,
  LabeledSpec,
  ChemEqSpec,
  NumberLineSpec,
  ColumnArithmeticSpec,
  FormulaSpec,
  GeometrySpec,
  ForceSpec,
  PlotSpec,
  BarSpec,
  VennSpec,
  TableSpec,
} from "@/components/homework/DiagramRenderer/types";
import "./svg-theme.css";
import "@/components/homework/diagram.css";

const MathAnimatorViewer = dynamic(
  () => import("@/components/math-animator/MathAnimatorViewer"),
  { ssr: false },
);

const Geogebra = dynamic(() => import("@/components/Geogebra"), {
  ssr: false,
});

const Scene3DRenderer = dynamic(() => import("./Scene3DRenderer"), {
  ssr: false,
});

const GeoMapRenderer = dynamic(() => import("./GeoMapRenderer"), {
  ssr: false,
});

const MagnetismRenderer = dynamic(() => import("./MagnetismRenderer"), {
  ssr: false,
});

const TimelineRenderer = dynamic(() => import("./TimelineRenderer"), {
  ssr: false,
});

const MoleculeRenderer = dynamic(() => import("./MoleculeRenderer"), {
  ssr: false,
});

const MechanicsRenderer = dynamic(() => import("./MechanicsRenderer"), {
  ssr: false,
});

const FunctionLabRenderer = dynamic(() => import("./FunctionLabRenderer"), {
  ssr: false,
});

const CircuitRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/circuit").then(
      (mod) => mod.CircuitDiagram,
    ),
  { ssr: false },
);

const OpticsRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/optics").then(
      (mod) => mod.OpticsDiagram,
    ),
  { ssr: false },
);

const TreeRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/tree").then(
      (mod) => mod.TreeDiagram,
    ),
  { ssr: false },
);

const ParticleRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/particle").then(
      (mod) => mod.ParticleDiagram,
    ),
  { ssr: false },
);

const PedigreeRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/pedigree").then(
      (mod) => mod.PedigreeDiagram,
    ),
  { ssr: false },
);

const LabeledRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/labeled").then(
      (mod) => mod.LabeledDiagram,
    ),
  { ssr: false },
);

const ChemEqRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/chemeq").then(
      (mod) => mod.ChemEqDiagram,
    ),
  { ssr: false },
);

const NumberLineRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/numberline").then(
      (mod) => mod.NumberLineDiagram,
    ),
  { ssr: false },
);

const ColumnArithmeticRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/columnarithmetic").then(
      (mod) => mod.ColumnArithmeticDiagram,
    ),
  { ssr: false },
);

const FormulaRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/formula").then(
      (mod) => mod.FormulaDiagram,
    ),
  { ssr: false },
);

const GeometryRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/geometry").then(
      (mod) => mod.GeometryDiagram,
    ),
  { ssr: false },
);

const ForceRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/force").then(
      (mod) => mod.ForceDiagram,
    ),
  { ssr: false },
);

const PlotRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/plot").then(
      (mod) => mod.PlotDiagram,
    ),
  { ssr: false },
);

const BarRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/bar").then(
      (mod) => mod.BarDiagram,
    ),
  { ssr: false },
);

const VennRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/venn").then(
      (mod) => mod.VennDiagram,
    ),
  { ssr: false },
);

const TableRenderer = dynamic(
  () =>
    import("@/components/homework/DiagramRenderer/venn").then(
      (mod) => mod.TableDiagram,
    ),
  { ssr: false },
);

function stripCodeFence(source: string): string {
  const trimmed = source.trim();
  const fenced = trimmed.match(
    /^```(?:json|javascript|js)?\s*([\s\S]*?)\s*```$/i,
  );
  return fenced ? fenced[1].trim() : trimmed;
}

function parseChartConfig(source: string): unknown {
  const raw = stripCodeFence(source);
  try {
    return JSON.parse(raw);
  } catch {
    const jsonish = raw
      .replace(/([{,]\s*)([A-Za-z_$][\w$]*)\s*:/g, '$1"$2":')
      .replace(/'([^'\\]*(?:\\.[^'\\]*)*)'/g, (_match, value: string) =>
        JSON.stringify(value.replace(/\\'/g, "'")),
      )
      .replace(/,\s*([}\]])/g, "$1");
    return JSON.parse(jsonish);
  }
}

import ChartGuide from "./ChartGuide";
import type { Chart as GuideChart } from "chart.js";

function ChartJsRenderer({ config }: { config: string }) {
  const { t } = useTranslation();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const chartRef = useRef<unknown>(null);
  const [guide, setGuide] = useState<GuideChart | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function render() {
      if (!canvasRef.current) return;

      try {
        const ChartModule = await import("chart.js/auto");
        const Chart = ChartModule.default;

        if (chartRef.current) {
          (chartRef.current as InstanceType<typeof Chart>).destroy();
          chartRef.current = null;
        }

        const parsedConfig = parseChartConfig(config) as import("chart.js").ChartConfiguration;

        if (cancelled) return;

        const instance = new Chart(canvasRef.current, parsedConfig);
        chartRef.current = instance;
        setGuide(instance);
        setError(null);
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : t("Failed to render chart"),
          );
        }
      }
    }

    void render();

    return () => {
      cancelled = true;
      if (chartRef.current) {
        (chartRef.current as { destroy: () => void }).destroy();
        chartRef.current = null;
      }
    };
  }, [config, t]);

  if (error) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 dark:border-red-900/60 dark:bg-red-950/30">
        <p className="text-sm font-medium text-red-600 dark:text-red-400">
          {t("Chart rendering error")}
        </p>
        <pre className="mt-2 whitespace-pre-wrap text-xs text-red-500">
          {error}
        </pre>
      </div>
    );
  }

  return (
    <div className="w-full">
      <div className="dt-chart-wrap relative w-full"><canvas ref={canvasRef} /></div>
      {guide && <ChartGuide key={guide.id} chart={guide}/>}
    </div>
  );
}

function HtmlRenderer({ html }: { html: string }) {
  const { t } = useTranslation();
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [height, setHeight] = useState(560);

  const prepared = useMemo(() => prepareIframeHtml(html || ""), [html]);

  useEffect(() => {
    const iframe = iframeRef.current;
    if (!iframe) return;
    iframe.srcdoc = prepared;
  }, [prepared]);

  // Listen for the iframe bridge: a sendPrompt() call (mirror into the composer
  // via the shared window event) or a height report (grow to fit, no clipping).
  useEffect(() => {
    const onMessage = (e: MessageEvent) => {
      const iframe = iframeRef.current;
      if (!iframe || e.source !== iframe.contentWindow) return;
      const data = e.data as { type?: string; text?: string; height?: number };
      if (!data || typeof data !== "object") return;
      if (data.type === "dt:visualize-prompt" && data.text) {
        window.dispatchEvent(
          new CustomEvent("dt:visualize-prompt", { detail: data.text }),
        );
      } else if (
        data.type === "dt:visualize-height" &&
        typeof data.height === "number" &&
        Number.isFinite(data.height)
      ) {
        setHeight(Math.min(2400, Math.max(240, Math.ceil(data.height) + 8)));
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  const handleOpenInNewTab = () => {
    // 2026-11-16：Tauri WebView2 拦截 window.open（桌面壳里按钮失效）——
    // 改为应用内 /viewer 全屏承载：产物 HTML 存 sessionStorage，路由传键。
    try {
      const wrapper = `<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${t("Visualization").replace(/[&<>]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[char]!)}</title><style>html,body{height:100%;width:100%;margin:0;background:#fff;}</style></head><body>${prepared}</body></html>`;
      const key = `viewer-${Date.now().toString(36)}`;
      sessionStorage.setItem(key, wrapper);
      window.location.href = `/viewer?key=${key}`;
    } catch {
      /* no-op */
    }
  };

  return (
    <div className="relative w-full">
      <button
        type="button"
        onClick={handleOpenInNewTab}
        className="absolute right-2 top-2 z-10 inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)]/90 px-2 py-1 text-[10px] font-medium text-[var(--muted-foreground)] backdrop-blur transition-colors hover:text-[var(--foreground)]"
      >
        <Maximize2 size={10} strokeWidth={1.8} />
        {t("Open fullscreen")}
      </button>
      <iframe
        ref={iframeRef}
        title={t("HTML visualization")}
        sandbox="allow-scripts"
        className="w-full rounded-lg border border-[var(--border)] bg-[var(--card)]"
        style={{ minHeight: 320, height }}
      />
    </div>
  );
}

function PluginIframeRenderer({ result }: { result: VisualizeCanvasResult }) {
  const { t } = useTranslation();
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [height, setHeight] = useState(560);
  const entryUrl = result.renderer.entry_url;

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const iframe = iframeRef.current;
      if (!iframe || event.source !== iframe.contentWindow) return;
      const data = event.data as {
        type?: string;
        text?: string;
        height?: number;
      };
      if (!data || typeof data !== "object") return;
      if (
        (data.type === "deeptutor:visualization:prompt" ||
          data.type === "dt:visualize-prompt") &&
        data.text
      ) {
        window.dispatchEvent(
          new CustomEvent("dt:visualize-prompt", { detail: data.text }),
        );
      }
      if (
        (data.type === "deeptutor:visualization:resize" ||
          data.type === "dt:visualize-height") &&
        typeof data.height === "number" &&
        Number.isFinite(data.height)
      ) {
        setHeight(Math.min(2400, Math.max(240, Math.ceil(data.height) + 8)));
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  if (!entryUrl) {
    return (
      <div className="p-4 text-sm text-red-600">
        {t("Visualizer renderer is unavailable")}
      </div>
    );
  }

  return (
    <iframe
      ref={iframeRef}
      src={entryUrl}
      title={result.presentation.title || result.renderer.id}
      sandbox="allow-scripts"
      className="w-full rounded-lg border-0 bg-[var(--card)]"
      style={{ minHeight: 320, height }}
      onLoad={() => {
        iframeRef.current?.contentWindow?.postMessage(
          {
            type: "deeptutor:visualization:render",
            schema_version: result.schema_version,
            renderer: result.renderer,
            payload: result.payload,
            presentation: result.presentation,
            interaction: result.interaction,
          },
          "*",
        );
      }}
    />
  );
}

// Per-page sequence used to scope SVG ids (see the scoping block below).
let svgScopeSeq = 0;

// Sanitize an SVG string for safe inline rendering: parse as XML, strip
// script/foreign-object/event-handler vectors, then reserialize. SVGs come from
// our own LLM and already pass a backend well-formedness check, but we still
// defend against prompt-injected <script>/on* handlers. Kept dependency-free
// (same sanitize→string contract as DOMPurify, so it can be swapped later).
function sanitizeSvg(raw: string): string {
  const trimmed = raw.trim();
  if (typeof DOMParser === "undefined") return "";
  const doc = new DOMParser().parseFromString(trimmed, "image/svg+xml");
  const root = doc.documentElement;
  if (!root || root.nodeName.toLowerCase() !== "svg") return "";
  if (root.getElementsByTagName("parsererror").length > 0) return "";

  const STRIP = [
    "script",
    "foreignObject",
    "iframe",
    "object",
    "embed",
    "audio",
    "video",
    "handler",
  ];
  root.querySelectorAll(STRIP.join(",")).forEach((n) => n.remove());

  const walk = (el: Element) => {
    const tag = el.nodeName.toLowerCase();
    for (const attr of Array.from(el.attributes)) {
      const name = attr.name.toLowerCase();
      const val = attr.value.replace(/\s+/g, "").toLowerCase();
      if (name.startsWith("on")) {
        el.removeAttribute(attr.name);
      } else if (
        (name === "href" || name === "xlink:href") &&
        (val.startsWith("javascript:") ||
          (val.startsWith("data:") && !val.startsWith("data:image/")))
      ) {
        el.removeAttribute(attr.name);
      } else if (name === "style" && val.includes("javascript:")) {
        el.removeAttribute(attr.name);
      } else if (
        (tag === "set" || tag === "animate") &&
        name === "attributename" &&
        val.startsWith("on")
      ) {
        // <set attributeName="onclick" .../> can inject a handler — drop it.
        el.remove();
        return;
      }
    }
    Array.from(el.children).forEach((child) => walk(child));
  };
  walk(root);

  // Scope ids so multiple inlined SVGs on one page don't collide: marker /
  // clipPath / gradient defs are referenced via url(#id) or href="#id". A bare
  // <img> kept each SVG in its own document; inline DOM shares one namespace,
  // so without this the 2nd+ figure's arrows/gradients break.
  const ids = new Set<string>();
  root.querySelectorAll("[id]").forEach((el) => {
    const id = el.getAttribute("id");
    if (id) ids.add(id);
  });
  if (ids.size) {
    const prefix = `dtsvg${svgScopeSeq++}-`;
    const rescope = (el: Element) => {
      const ownId = el.getAttribute("id");
      if (ownId && ids.has(ownId)) el.setAttribute("id", prefix + ownId);
      for (const attr of Array.from(el.attributes)) {
        const lname = attr.name.toLowerCase();
        let v = attr.value.replace(
          /url\(\s*(['"]?)#([^)'"\s]+)\1\s*\)/g,
          (m, q, id) => (ids.has(id) ? `url(${q}#${prefix}${id}${q})` : m),
        );
        if (
          (lname === "href" || lname.endsWith(":href")) &&
          v.charAt(0) === "#" &&
          ids.has(v.slice(1))
        ) {
          v = `#${prefix}${v.slice(1)}`;
        } else if (
          lname === "aria-labelledby" ||
          lname === "aria-describedby"
        ) {
          v = v
            .split(/\s+/)
            .map((token) => (ids.has(token) ? prefix + token : token))
            .join(" ");
        }
        if (v !== attr.value) el.setAttribute(attr.name, v);
      }
      Array.from(el.children).forEach((child) => rescope(child));
    };
    rescope(root);
  }

  return root.outerHTML;
}

// ---------------------------------------------------------------------------
// KaTeX 数学升级（2026-11-15）：SVG 卡片里的公式是 unicode 纯文本（√27、
// |1 − √3|），与气泡的 KaTeX 排版（带括线的根号、数学斜体）观感割裂——
// 用户圈出同一表达式两处长得不一样。这里把"数学形态"的 <text> 升级为
// foreignObject 内嵌的 KaTeX HTML（与气泡同一引擎，katex 前端已自带）。
// 纯中文说明行不动；识别不出/失败的 <text> 原样保留。

const SVG_NS = "http://www.w3.org/2000/svg";
const XHTML_NS = "http://www.w3.org/1999/xhtml";

/** 这段文本够"数学"才升级：无 CJK、含数学记号（√ − = × ÷ | 上标等）。 */
function isSvgMathText(text: string): boolean {
  const v = text.trim();
  if (!v || v.length > 60) return false;
  if (/[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/.test(v)) return false;
  if (!/[=+\-−×÷|√]|\d/.test(v)) return false;
  // 至少一个"强数学记号"——纯数字/字母串（比如编号 "01"）不升级
  return /[√−×÷≈≠±|⁻⁰¹²³⁴⁵⁶⁷⁸⁹]|\^/.test(v);
}

/** KaTeX 不认识 ①②③ 与 unicode √ —— 预处理成 LaTeX 命令：
 *  ①②③ 前缀摘出来按普通文本渲染，√+数字/字母 转 \sqrt{...}。 */
function preprocessForKatex(s: string): { prefix: string; body: string } {
  const prefix = s.match(/^[①②③④⑤⑥⑦⑧⑨⑩]+\s*/);
  let body = prefix ? s.slice(prefix[0].length) : s;
  body = body.replace(/√\s*([0-9]+(?:\.[0-9]+)?)/g, "\\sqrt{$1}");
  body = body.replace(/√\s*([a-zA-Z])(?![a-zA-Z])/g, "\\sqrt{$1}");
  return { prefix: prefix ? prefix[0].trim() : "", body };
}

/** katex 渲染失败时回退为转义后的原文本（不挂红、不空块）。 */
function renderSvgMath(text: string, fontSize: number): string {
  try {
    const { prefix, body } = preprocessForKatex(text);
    const math = katex.renderToString(body, {
      throwOnError: false,
      output: "html",
      displayMode: false,
    });
    return prefix
      ? `<span style="margin-right:0.35em">${prefix}</span>${math}`
      : math;
  } catch {
    return `<span style="font-family:serif">${text
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")}</span>`;
  }
}

/** 把 sanitized SVG 里数学形态的 <text> 换成 foreignObject + KaTeX。 */
function upgradeSvgMath(svgHtml: string): string {
  const holder = document.createElement("div");
  holder.innerHTML = svgHtml;
  const root = holder.querySelector("svg");
  if (!root) return svgHtml;
  const texts = Array.from(root.querySelectorAll("text"));
  for (const t of texts) {
    const content = (t.textContent || "").trim();
    if (!isSvgMathText(content)) continue;
    // 从属性读几何信息（font-size 可能写在内联 style 或 class 上）
    const x = parseFloat(t.getAttribute("x") || "0");
    const y = parseFloat(t.getAttribute("y") || "0");
    let fontSize = parseFloat(t.getAttribute("font-size") || "");
    if (!Number.isFinite(fontSize)) {
      const m = /font-size\s*:\s*([\d.]+)px/.exec(t.getAttribute("style") || "");
      if (m) fontSize = parseFloat(m[1]);
      else if (t.getAttribute("class")?.split(/\s+/).includes("ts")) fontSize = 12;
      else fontSize = 14;
    }
    const anchor = (t.getAttribute("text-anchor") || "start").toLowerCase();
    // KaTeX HTML 的宽度估算：字符数 × 字号 × 0.62（含根号/分式再放宽），下限 48
    const estWidth = Math.max(48, content.length * fontSize * 0.62);
    const boxH = fontSize * 2.4;
    const boxY = y - fontSize * 1.5;
    let boxX = x;
    if (anchor === "middle") boxX = x - estWidth / 2;
    else if (anchor === "end") boxX = x - estWidth;
    const fo = document.createElementNS(SVG_NS, "foreignObject");
    fo.setAttribute("x", String(boxX));
    fo.setAttribute("y", String(boxY));
    fo.setAttribute("width", String(estWidth));
    fo.setAttribute("height", String(boxH));
    const div = document.createElementNS(XHTML_NS, "div");
    div.setAttribute("xmlns", XHTML_NS);
    div.style.cssText =
      `font-size:${fontSize}px;line-height:1.2;white-space:nowrap;` +
      `display:flex;align-items:center;height:100%;justify-content:${
        anchor === "middle" ? "center" : anchor === "end" ? "flex-end" : "flex-start"
      }`;
    div.innerHTML = renderSvgMath(content, fontSize);
    fo.appendChild(div);
    if (t.parentNode) t.parentNode.replaceChild(fo, t);
  }
  return holder.innerHTML;
}

function SvgFigure({ svg }: { svg: string }) {
  const { t } = useTranslation();
  const trimmed = svg.trim();
  const looksSvg = trimmed.startsWith("<svg") || trimmed.startsWith("<?xml");

  // Client-only component (mounted via dynamic ssr:false), so DOMParser is
  // always available and there's no SSR/hydration concern — sanitize in useMemo.
  const safe = useMemo(
    () => (looksSvg ? upgradeSvgMath(sanitizeSvg(trimmed)) : ""),
    [looksSvg, trimmed],
  );

  if (!looksSvg || !safe) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 dark:border-red-900/60 dark:bg-red-950/30">
        <p className="text-sm font-medium text-red-600 dark:text-red-400">
          {t("SVG rendering error")}
        </p>
        <pre className="mt-2 whitespace-pre-wrap text-xs text-red-500">
          {looksSvg
            ? t("SVG could not be safely rendered")
            : t("Invalid SVG: does not start with <svg")}
        </pre>
      </div>
    );
  }

  // Inline (not <img>) so host CSS and the SVG's own <style> apply. Clicking a
  // node carrying data-prompt drops a follow-up question into the composer (via
  // a window event the chat page listens for) — prefilled, not auto-sent.
  const onSvgClick = (e: MouseEvent<HTMLDivElement>) => {
    const node = (e.target as Element).closest?.("[data-prompt]");
    const prompt = node?.getAttribute("data-prompt")?.trim();
    if (prompt) {
      window.dispatchEvent(
        new CustomEvent("dt:visualize-prompt", { detail: prompt }),
      );
    }
  };

  return (
    <div
      className="dt-svg-root flex justify-center overflow-x-auto"
      onClick={onSvgClick}
      dangerouslySetInnerHTML={{ __html: safe }}
    />
  );
}

// A model occasionally emits several <svg> blocks in one response, and the
// backend extractor concatenates everything from the first <svg to the last
// </svg> — so one code.content can hold multiple svgs with colliding ids
// (marker/gradient/clipPath). Split them and render each as its own figure,
// independently sanitized and id-scoped, instead of one malformed multi-root
// document where only the last svg's defs win.
function splitSvgBlocks(raw: string): string[] {
  const blocks = raw.match(/<svg[\s\S]*?<\/svg>/gi);
  return blocks && blocks.length ? blocks : [raw.trim()];
}

function SvgRenderer({ svg }: { svg: string }) {
  const blocks = useMemo(() => splitSvgBlocks(svg.trim()), [svg]);
  if (blocks.length <= 1) {
    return <SvgFigure svg={blocks[0] ?? svg} />;
  }
  return (
    <div className="flex w-full flex-col gap-4">
      {blocks.map((block, i) => (
        <SvgFigure key={i} svg={block} />
      ))}
    </div>
  );
}

/**
 * 过程模式：图可以留（已知条件/结构），结论不能留。
 * caption/description 是模型写结论最常落的两个字段；直接去掉，避免
 * "答案留给你"的横幅旁边卡片自己把答案说出来。图内标签由 prompt 约束，
 * optics 则由 showAnswer 决定是否画像/出射光线。
 */
function redactAnswerFields(value: unknown): unknown {
  if (!value || typeof value !== "object" || Array.isArray(value)) return value;
  const copy = { ...(value as Record<string, unknown>) };
  delete copy.caption;
  delete copy.description;
  return copy;
}

function CanvasVisualization({
  result,
  hideAnswer,
  illustrationSource,
  onRetryGeogebra,
}: {
  result: VisualizeCanvasResult;
  hideAnswer?: boolean;
  illustrationSource?: string;
  onRetryGeogebra?: (feedback: string) => void;
}) {
  const { t } = useTranslation();
  if (result.renderer.target === "iframe") {
    return <PluginIframeRenderer result={result} />;
  }

  const data = hideAnswer ? redactAnswerFields(result.payload.data) : result.payload.data;
  const renderer = result.renderer.native_renderer || result.render_type;
  if (renderer === "svg") {
    return <SvgRenderer svg={result.code.content} />;
  }
  if (renderer === "mermaid" || renderer === "mindmap") {
    const labels = mermaidNodeLabels(result.code.content);
    if (labels.length > 12) {
      return <MermaidTextFallback labels={labels} />;
    }
    return <Mermaid chart={result.code.content} />;
  }
  if (renderer === "html") {
    return <HtmlRenderer html={result.code.content} />;
  }
  if (renderer === "chartjs") {
    return <ChartJsRenderer config={result.code.content} />;
  }
  if (renderer === "scene3d") {
    return (
      <Scene3DRenderer
        spec={data}
        title={result.presentation.title}
      />
    );
  }
  if (renderer === "geo-map") {
    return <GeoMapRenderer spec={data} />;
  }
  if (renderer === "magnetism") {
    return <MagnetismRenderer spec={data} />;
  }
  if (renderer === "timeline") {
    return <TimelineRenderer spec={data} />;
  }
  if (renderer === "molecule") {
    return <MoleculeRenderer spec={data} />;
  }
  if (renderer === "mechanics") {
    return <MechanicsRenderer spec={data} />;
  }
  if (renderer === "function-lab") {
    return <FunctionLabRenderer spec={data} />;
  }
  if (renderer === "circuit") {
    const spec = data as { parts?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.parts) || spec.parts.length === 0) {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Circuit payload is invalid: parts are missing.")}
        </div>
      );
    }
    return <CircuitRenderer spec={spec as unknown as CircuitSpec} />;
  }
  if (renderer === "optics") {
    const spec = data as { scene?: unknown } | undefined;
    if (
      !spec ||
      (spec.scene !== "lens" &&
        spec.scene !== "mirror" &&
        spec.scene !== "refraction" &&
        spec.scene !== "eye" &&
        spec.scene !== "layers" &&
        spec.scene !== "two-lens")
    ) {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Optics payload is invalid: scene must be lens, mirror, refraction, eye, layers or two-lens.")}
        </div>
      );
    }
    return (
      <OpticsRenderer
        spec={spec as unknown as OpticsSpec}
        showAnswer={!hideAnswer}
      />
    );
  }
  if (renderer === "tree") {
    const spec = data as { branches?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.branches) || spec.branches.length === 0) {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Tree payload is invalid: branches are missing.")}
        </div>
      );
    }
    return <TreeRenderer spec={data as TreeSpec} />;
  }
  if (renderer === "particle") {
    const spec = data as { atoms?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.atoms) || spec.atoms.length === 0) {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Particle payload is invalid: atoms are missing.")}
        </div>
      );
    }
    return <ParticleRenderer spec={data as ParticleSpec} />;
  }
  if (renderer === "pedigree") {
    const spec = data as { individuals?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.individuals) || spec.individuals.length === 0) {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Pedigree payload is invalid: individuals are missing.")}
        </div>
      );
    }
    return <PedigreeRenderer spec={data as PedigreeSpec} />;
  }
  if (renderer === "labeled") {
    const spec = data as { body?: unknown; parts?: unknown } | undefined;
    if (!spec || !spec.body || !Array.isArray(spec.parts)) {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Labeled payload is invalid: body or parts are missing.")}
        </div>
      );
    }
    return <LabeledRenderer spec={data as LabeledSpec} source={illustrationSource} />;
  }
  if (renderer === "chem-eq") {
    const spec = data as { left?: unknown; right?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.left) || !Array.isArray(spec.right)) {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Chemical equation payload is invalid: left/right are missing.")}
        </div>
      );
    }
    return <ChemEqRenderer spec={data as ChemEqSpec} />;
  }
  if (renderer === "number-line") {
    const spec = data as { min?: unknown; max?: unknown } | undefined;
    if (!spec || typeof spec.min !== "number" || typeof spec.max !== "number") {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Number line payload is invalid: min/max are missing.")}
        </div>
      );
    }
    return <NumberLineRenderer spec={data as NumberLineSpec} />;
  }
  if (renderer === "fraction-bars") return <FractionBars data={data} />;
  if (renderer === "column-arithmetic") {
    const spec = data as { a?: unknown; b?: unknown; result?: unknown } | undefined;
    if (
      !spec ||
      typeof spec.a !== "string" ||
      typeof spec.b !== "string" ||
      typeof spec.result !== "string"
    ) {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Column arithmetic payload is invalid: a/b/result are missing.")}
        </div>
      );
    }
    return <ColumnArithmeticRenderer spec={data as ColumnArithmeticSpec} />;
  }
  if (renderer === "geometry") {
    const spec = data as { points?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.points) || spec.points.length < 2) {
      return <div className="p-4 text-sm text-red-600">{t("Geometry payload is invalid: points are missing.")}</div>;
    }
    return <GeometryRenderer spec={data as GeometrySpec} />;
  }
  if (renderer === "force") {
    const spec = data as { forces?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.forces) || spec.forces.length === 0) {
      return <div className="p-4 text-sm text-red-600">{t("Force payload is invalid: forces are missing.")}</div>;
    }
    return <ForceRenderer spec={data as ForceSpec} />;
  }
  if (renderer === "plot") {
    const spec = data as { series?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.series) || spec.series.length === 0) {
      return <div className="p-4 text-sm text-red-600">{t("Plot payload is invalid: series are missing.")}</div>;
    }
    return <PlotRenderer spec={data as PlotSpec} />;
  }
  if (renderer === "bar") {
    const spec = data as { rows?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.rows) || spec.rows.length === 0) {
      return <div className="p-4 text-sm text-red-600">{t("Bar payload is invalid: rows are missing.")}</div>;
    }
    return <BarRenderer spec={data as BarSpec} />;
  }
  if (renderer === "venn") {
    const spec = data as { circles?: unknown } | undefined;
    if (!spec || !Array.isArray(spec.circles) || spec.circles.length < 2) {
      return <div className="p-4 text-sm text-red-600">{t("Venn payload is invalid: circles are missing.")}</div>;
    }
    return <VennRenderer spec={data as VennSpec} />;
  }
  if (renderer === "table") {
    const spec = data as { headers?: unknown; rows?: unknown } | undefined;
    if (
      !spec ||
      !Array.isArray(spec.headers) ||
      spec.headers.length === 0 ||
      !Array.isArray(spec.rows) ||
      spec.rows.length === 0
    ) {
      return <div className="p-4 text-sm text-red-600">{t("Table payload is invalid: headers or rows are missing.")}</div>;
    }
    return <TableRenderer spec={data as TableSpec} />;
  }
  if (renderer === "formula") {
    const spec = data as { latex?: unknown; steps?: unknown } | undefined;
    const hasLatex = typeof spec?.latex === "string" && Boolean(spec.latex.trim());
    const hasSteps =
      Array.isArray(spec?.steps) &&
      spec.steps.some(
        (step) =>
          step &&
          typeof step === "object" &&
          typeof (step as { latex?: unknown }).latex === "string" &&
          Boolean((step as { latex: string }).latex.trim()),
      );
    if (!spec || (!hasLatex && !hasSteps)) {
      return (
        <div className="p-4 text-sm text-red-600">
          {t("Formula payload is invalid: latex or steps is missing.")}
        </div>
      );
    }
    const formula = data as FormulaSpec;
    if (hideAnswer && formula.steps?.length) {
      // 过程模式：推导可以看，最后一步（通常就是答案）留给孩子。
      return (
        <FormulaRenderer
          spec={{
            ...formula,
            steps: formula.steps.slice(0, -1),
            caption: "最后一步留给你。",
          }}
        />
      );
    }
    return <FormulaRenderer spec={formula} />;
  }
  if (renderer === "geogebra") {
    const raw = data;
    const payload =
      raw &&
      typeof raw === "object" &&
      Array.isArray((raw as { commands?: unknown }).commands)
        ? (raw as {
            app_name?: string;
            commands: string[];
            view?: {
              x_min: number;
              x_max: number;
              y_min: number;
              y_max: number;
            };
          })
        : undefined;
    return (
      <Geogebra
        payload={payload}
        script={payload ? "" : result.code.content}
        title={result.presentation.title}
        onRetry={onRetryGeogebra}
      />
    );
  }
  return (
    <div className="p-4 text-sm text-red-600">
      {t("No native renderer is registered for {{renderer}}.", {
        renderer: renderer || result.render_type,
      })}
    </div>
  );
}

/** 本轮实际用的渲染器类别：图解（静态）/ 交互 / 动画。 */
function visualizationCategory(result: VisualizeCanvasResult): string {
  const renderer = result.renderer.native_renderer || result.render_type;
  if (renderer === "manim_video" || renderer === "manim_image") return "Animation";
  if (
    renderer === "html" ||
    renderer === "geogebra" ||
    renderer === "scene3d" ||
    renderer === "geo-map" ||
    renderer === "magnetism" ||
    renderer === "timeline" ||
    renderer === "molecule" ||
    renderer === "mechanics" ||
    renderer === "fraction-bars" ||
    renderer === "function-lab"
  ) {
    return "Interactive";
  }
  return "Diagram";
}

/**
 * 工具参数偶尔把 XML/DSML 尾巴一起塞进 description（2026-12-07 物理卷实测：
 * 结论末尾出现 `</description> <｜｜DSML｜｜ parameter name="alt_text" ...`）。
 * 展示层先截断，避免学生看到模型协议碎片。
 */
function cleanPresentationText(value?: string): string {
  if (!value) return "";
  return value
    .replace(/<\/description>[\s\S]*$/i, "")
    .replace(/<[｜|]{2}DSML[\s\S]*$/i, "")
    .replace(/<\/?[a-zA-Z][^>]*>/g, "")
    .trim();
}

/**
 * 旧会话只存了代码块，`presentation.description` 在重新打开时可能为空；
 * 图（尤其 Mermaid）万一渲染失败，学生就只剩一张空白卡片。代码里通常
 * 已经写了“答案：…”，抽出来当兜底结论，至少让答案可见。
 */
function answerFromPayload(value?: string): string {
  const text = String(value || "");
  if (!text) return "";
  const matches = Array.from(text.matchAll(/答案\s*[：:]\s*([^"\\\n<>]{1,50})/g));
  const last = matches.length ? matches[matches.length - 1][1].trim() : "";
  return last ? `答案：${last}` : "";
}

/**
 * Mermaid 节点太多时会拉成一条很宽的图，缩到屏幕上字小到看不清
 * （2026-12-07 化学分类题：viewBox 5574×734）。抽出节点文字改成竖排
 * 清单，比让学生横向找 24 个节点友好。
 */
function mermaidNodeLabels(value?: string): string[] {
  const text = String(value || "")
    .replace(/^```(?:mermaid)?\s*/i, "")
    .replace(/```\s*$/, "");
  if (!text.trim()) return [];
  const labels: string[] = [];
  const re = /(?:^|\s)[A-Za-z_][\w-]*\s*(?:\[|\(|\{)\s*"?([^"\]\)\}\n]+)"?\s*(?:\]|\)|\})/g;
  let match: RegExpExecArray | null;
  while ((match = re.exec(text))) {
    // Mermaid 标签里的 <br/> 是它自己的换行语法；React 会把字符串当纯文本，
    // 不转换就会把 "<br/>" 原样显示在文字版清单里。
    const label = match[1]
      .replace(/\\n/g, "\n")
      .replace(/<br\s*\/?>/gi, "\n")
      .replace(/<\/?[a-zA-Z][^>]*>/g, "")
      .replace(/[ \t]+/g, " ")
      .replace(/\n\s+/g, "\n")
      .trim();
    if (label && !labels.includes(label)) labels.push(label);
  }
  return labels.slice(0, 60);
}

function MermaidTextFallback({ labels }: { labels: string[] }) {
  const { t } = useTranslation();
  return (
    <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-3">
      <p className="mb-2 text-[11px] leading-relaxed text-[var(--muted-foreground)]">
        {t("Too many nodes — switched to a readable text version.")}
      </p>
      <ol className="space-y-1.5 text-[13px] leading-relaxed text-[var(--foreground)]">
        {labels.map((label, index) => (
          <li key={`${index}-${label}`} className="flex gap-2">
            <span className="mt-[3px] inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-[var(--muted)] text-[9px] font-medium text-[var(--muted-foreground)]">
              {index + 1}
            </span>
            <span className="whitespace-pre-line">{label}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function visualizationLabel(result: VisualizeCanvasResult): string {
  const renderer = result.renderer.native_renderer || result.render_type;
  const title = cleanPresentationText(result.presentation.title);
  if (renderer === "chartjs") {
    return `Chart.js · ${result.analysis.chart_type || "chart"}`;
  }
  if (renderer === "mermaid") {
    return `Mermaid · ${result.analysis.chart_type || "diagram"}`;
  }
  if (renderer === "mindmap") {
    return `Mind map · ${title || "topics"}`;
  }
  return title ? `${result.renderer.id} · ${title}` : result.renderer.id;
}

/**
 * Seedream 图生图指令：只负责“画得更像教材插图”，不负责文字/标签。
 * 结构、数量、连接关系必须服从原题；标签由下方矢量图保留，避免 AI 写错
 * 化学式、细胞器名称或单位。
 */
const ILLUSTRATION_PROMPT = [
  "把这张题目图片重绘成清晰的白底教材插图，用于中学课堂讲解。",
  "必须保持原图的构图、物体数量、连接关系、相对位置和比例：",
  "化学实验装置的导管/电极/液面/仪器连接不能改变；生物结构的层级、位置、数量不能改变；",
  "如果是选择题里的多个小图，请按原图布局并排重绘，保持每个小图的对应关系。",
  "只画图形，不要写任何文字、字母、数字、标签、公式或水印；",
  "不要添加原图没有的仪器、细胞器、结构、物质或标注；",
  "线条干净、颜色柔和、教科书风格，无阴影、无边框、无水印，纯白背景。",
].join("");

/** “换一种画法”的可选渲染器；AI 插图和矢量图共用同一份菜单。 */
const SWAP_RENDER_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "auto", label: "自动选择" },
  { value: "formula", label: "公式推导" },
  { value: "geometry", label: "平面几何" },
  { value: "force", label: "受力图" },
  { value: "plot", label: "函数图像" },
  { value: "bar", label: "线段图" },
  { value: "venn", label: "韦恩图" },
  { value: "table", label: "表格/逻辑矩阵" },
  { value: "geogebra", label: "动态几何" },
  { value: "scene3d", label: "3D 几何" },
  { value: "geo-map", label: "地图/等高线" },
  { value: "magnetism", label: "磁场/电磁感应" },
  { value: "timeline", label: "历史时间轴" },
  { value: "molecule", label: "分子 3D 结构" },
  { value: "mechanics", label: "抛体运动" },
  { value: "function-lab", label: "函数参数实验室" },
  { value: "views3d", label: "三视图" },
  { value: "mermaid", label: "流程图" },
  { value: "mindmap", label: "思维导图" },
  { value: "chartjs", label: "统计图" },
  { value: "svg", label: "示意图" },
  { value: "html", label: "交互演示" },
  { value: "circuit", label: "电路图" },
  { value: "optics", label: "光路图" },
  { value: "tree", label: "概率树" },
  { value: "particle", label: "微观粒子" },
  { value: "pedigree", label: "遗传系谱" },
  { value: "labeled", label: "结构标注" },
  { value: "chem-eq", label: "化学方程式" },
  { value: "number-line", label: "数轴" },
  { value: "fraction-bars", label: "等长分数条" },
  { value: "column-arithmetic", label: "小学竖式" },
];

export default function VisualizationViewer({
  result,
  hideAnswer = false,
  onSwapVisualization,
  illustrationSource,
}: {
  result: VisualizeResult;
  /** 过程模式（提示优先）：隐藏结论/caption/代码，optics 只画已知条件 */
  hideAnswer?: boolean;
  /** “换一种讲法”：用同一道题重跑一轮，指定渲染器；不改默认偏好。
   *  第二个参数是运行时失败记录（如 GeoGebra 未生效命令），重跑时交给模型修正。 */
  onSwapVisualization?: (renderMode: string, feedback?: string) => void;
  /** 原题裁图：Seedream 图生图的参考图（只用于“生成教材插图”）。 */
  illustrationSource?: string;
}) {
  const { t } = useTranslation();

  // All hooks must run unconditionally before any early return — React
  // requires a stable hook order across renders. The text-path body below
  // is the only consumer of these states; the manim path returns earlier
  // and ignores them.
  const [showCode, setShowCode] = useState(false);
  const [copied, setCopied] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [illustration, setIllustration] = useState<{ url: string; model?: string } | null>(null);
  const [illustrationBusy, setIllustrationBusy] = useState(false);
  const [illustrationError, setIllustrationError] = useState("");
  const [illustrationFullscreen, setIllustrationFullscreen] = useState(false);

  useEffect(() => {
    if (!fullscreen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setFullscreen(false);
    };
    document.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [fullscreen]);

  useEffect(() => {
    if (!illustrationFullscreen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIllustrationFullscreen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [illustrationFullscreen]);

  if (isManimResult(result)) {
    return <MathAnimatorViewer result={result.manim} />;
  }

  // TypeScript narrows ``result`` to the text-only variant from here on.
  // HTML iframe already provides its own "Open in new tab" affordance; the
  // sandboxed iframe also doesn't behave well inside a re-rendered modal.
  const supportsFullscreen =
    result.renderer.target !== "iframe" &&
    result.renderer.native_renderer !== "html";
  // 3D 交互图在聊天宽度里通常比可视区高：默认只露一屏预览，底部给一个明确的
  // “全屏查看”。GeoGebra 固定 480px 高，裁切会切掉地面线、P 点和底部标注，
  // 所以直接按完整画布展示（右上角仍保留全屏按钮）。
  const interactivePreview =
    supportsFullscreen &&
    visualizationCategory(result) === "Interactive" &&
    result.renderer.native_renderer !== "geogebra";
  const canIllustrate = Boolean(illustrationSource) && !hideAnswer;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(result.code.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* clipboard API may be unavailable */
    }
  };

  const generateIllustration = async () => {
    if (!illustrationSource || illustrationBusy) return;
    setIllustrationBusy(true);
    setIllustrationError("");
    try {
      // 附件可能存的是服务端 URL（不是 dataURL）；Seedream 图生图接口要求
      // dataURL，先取回图片再本地转码。
      let source = illustrationSource;
      if (!source.startsWith("data:")) {
        const imageResponse = await apiFetch(source);
        if (!imageResponse.ok) {
          throw new Error("原题图片读取失败，请重试");
        }
        const blob = await imageResponse.blob();
        source = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result || ""));
          reader.onerror = () => reject(new Error("原题图片读取失败"));
          reader.readAsDataURL(blob);
        });
      }
      const response = await apiFetch(apiUrl("/api/homework/seededit-clean"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image: source,
          instruction: ILLUSTRATION_PROMPT,
        }),
      });
      const data = (await response.json()) as {
        ok?: boolean;
        image?: string;
        model?: string;
        error?: string;
      };
      if (!response.ok || !data.ok || !data.image) {
        throw new Error(data.error || "教材插图生成失败");
      }
      setIllustration({ url: data.image, model: data.model });
    } catch (error) {
      setIllustrationError(
        error instanceof Error ? error.message : "教材插图生成失败，请稍后重试",
      );
    } finally {
      setIllustrationBusy(false);
    }
  };

  const conclusionText =
    cleanPresentationText(result.presentation.description) ||
    answerFromPayload(result.code?.content);
  // 单选题推出多个正确选项：不要只丢一个“CD”给学生，明确提示题目可能有问题。
  const multiAnswer =
    /答案[选为是]?\s*[：:]?\s*([A-D]{2,})/.exec(conclusionText)?.[1] ?? "";

  return (
    <div className="space-y-2.5">
      {/* 原图对照（2026-12-07）：生物/化学/地理的结构、位置、数据
          以原题图为准；生成图只讲思路，不能替代原图。 */}
      {illustrationSource && !hideAnswer && (result.renderer.native_renderer || result.render_type) !== "labeled" ? (
        <details open className="overflow-hidden rounded-2xl border border-[var(--border)] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.04)]">
          <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 border-b border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[11.5px] font-medium text-[var(--foreground)] [&::-webkit-details-marker]:hidden">
            <ImageIcon size={13} strokeWidth={2} className="text-[var(--primary)]" />
            {t("Original figure")}
            <span className="text-[10.5px] font-normal text-[var(--muted-foreground)]">
              {t("Structure, position and data follow the original; the diagram below explains the method.")}
            </span>
          </summary>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={illustrationSource}
            alt={t("Original figure")}
            className="max-h-[42vh] w-full bg-white object-contain"
          />
        </details>
      ) : null}
      {/* Seedream 教材插图：只负责“更形象”，标签/数值仍以下方矢量图为准 */}
      {illustration ? (
        <div className="overflow-hidden rounded-2xl border border-[var(--border)] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.04)]">
          <div className="flex flex-wrap items-center gap-2 border-b border-[var(--border)] bg-[var(--card)] px-3 py-2">
            <span className="inline-flex items-center gap-1.5 text-[11.5px] font-medium text-[var(--foreground)]">
              <Sparkles size={13} strokeWidth={2} className="text-[var(--primary)]" />
              AI 教材插图
            </span>
            <span className="text-[10.5px] text-[var(--muted-foreground)]">
              结构和标签请对照下方示意图核对
            </span>
            <span className="ml-auto flex items-center gap-1.5">
              {onSwapVisualization ? (
                <select
                  value=""
                  onChange={(event) => {
                    const mode = event.target.value;
                    if (!mode) return;
                    setIllustration(null);
                    onSwapVisualization(mode);
                  }}
                  aria-label="换一种画法"
                  className="h-7 shrink-0 rounded-md border border-[var(--border)] bg-[var(--background)] px-1.5 text-[11px] text-[var(--muted-foreground)] outline-none hover:text-[var(--foreground)]"
                >
                  <option value="">换一种画法</option>
                  {SWAP_RENDER_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              ) : null}
              <button
                type="button"
                onClick={() => setIllustrationFullscreen(true)}
                className="inline-flex h-7 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 text-[11px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              >
                <Maximize2 size={11} />
                {t("Fullscreen")}
              </button>
              <button
                type="button"
                disabled={illustrationBusy}
                onClick={() => void generateIllustration()}
                className="inline-flex h-7 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 text-[11px] text-[var(--muted-foreground)] hover:text-[var(--foreground)] disabled:opacity-40"
              >
                <RefreshCw size={11} className={illustrationBusy ? "animate-spin" : ""} />
                重新生成
              </button>
              <button
                type="button"
                onClick={() => setIllustration(null)}
                className="inline-flex h-7 items-center gap-1 rounded-md px-2 text-[11px] text-[var(--muted-foreground)] hover:bg-[var(--muted)]/60 hover:text-[var(--foreground)]"
              >
                <X size={11} /> 收起
              </button>
            </span>
          </div>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={illustration.url}
            alt="AI 教材插图"
            className="block w-full bg-white object-contain"
          />
          {illustrationError ? (
            <p className="border-t border-[var(--border)] px-3 py-1.5 text-[10.5px] text-red-600">
              {illustrationError}
            </p>
          ) : null}
        </div>
      ) : null}
      {illustrationBusy && !illustration ? (
        <div className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[11.5px] text-[var(--muted-foreground)]">
          <RefreshCw size={12} className="animate-spin text-[var(--primary)]" />
          正在生成教材插图（约 1–2 分钟）…
        </div>
      ) : null}
      {/* Visualization area */}
      <div
        data-visualization-card="true"
        className={`relative ${
          result.renderer.target === "iframe" ||
          result.renderer.native_renderer === "html"
            ? "overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--background)]"
            : "overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--card)] px-3 pb-2 pt-5 shadow-[0_1px_2px_rgba(0,0,0,0.04)] sm:px-4 sm:pb-2 sm:pt-5"
        }`}
      >
        {supportsFullscreen && (
          <button
            type="button"
            onClick={() => setFullscreen(true)}
            className="absolute right-2 top-2 z-10 inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)]/90 px-2 py-1 text-[10px] font-medium text-[var(--muted-foreground)] backdrop-blur transition-colors hover:text-[var(--foreground)]"
          >
            <Maximize2 size={10} strokeWidth={1.8} />
            {t("Fullscreen")}
          </button>
        )}
        <div className={interactivePreview ? "relative max-h-[min(52vh,420px)] overflow-hidden" : undefined}>
          <CanvasVisualization
            result={result}
            hideAnswer={hideAnswer} illustrationSource={hideAnswer ? undefined : illustrationSource}
            onRetryGeogebra={
              onSwapVisualization
                ? (feedback) => onSwapVisualization("geogebra", feedback)
                : undefined
            }
          />
          {interactivePreview ? (
            <div className="pointer-events-none absolute inset-x-0 bottom-0 flex justify-center bg-gradient-to-t from-[var(--card)] via-[var(--card)]/85 to-transparent pb-3 pt-12">
              <button
                type="button"
                onClick={() => setFullscreen(true)}
                className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full bg-[var(--foreground)] px-3.5 py-2 text-[11.5px] font-medium text-[var(--background)] shadow-lg transition-transform active:scale-95"
              >
                <Maximize2 size={12} strokeWidth={2} />
                {t("Fullscreen to drag and explore")}
              </button>
            </div>
          ) : null}
        </div>
      </div>

      {/* 结论句（2026-11-18）：图形之外必须有一句可读的答案/判断——
          真机反馈「只有图没有结论」。description 由 submit_visualization 必填。
          过程模式（2026-11-24）：结论先留白，否则"答案留给你"的横幅
          旁边卡片自己把答案说出来。 */}
      {hideAnswer ? (
        <p className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[13px] leading-relaxed text-[var(--muted-foreground)]">
          {t("Conclusion hidden until you answer")}
        </p>
      ) : conclusionText ? (
        <p className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[13px] leading-relaxed text-[var(--foreground)]">
          <span className="mr-1.5 font-medium text-[var(--muted-foreground)]">{t("Conclusion")} ·</span>
          {conclusionText}
        </p>
      ) : null}

      {!hideAnswer && multiAnswer ? (
        <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[12px] leading-relaxed text-amber-800">
          <span className="font-medium">{t("Multiple correct options")}</span> ·{" "}
          {t("The question may be flawed; if it is single-choice, follow your teacher or the answer key.")}
        </p>
      ) : null}

      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-2">
        {!hideAnswer ? (
          <>
            <button
              type="button"
              onClick={() => setShowCode((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[11px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
            >
              <Code2 size={12} strokeWidth={1.8} />
              {showCode ? t("Hide code") : t("Show code")}
            </button>

            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[11px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
            >
              {copied ? (
                <Check size={12} strokeWidth={1.8} />
              ) : (
                <Copy size={12} strokeWidth={1.8} />
              )}
              {copied ? t("Copied") : t("Copy code")}
            </button>
          </>
        ) : null}

        {canIllustrate ? (
          <button
            type="button"
            disabled={illustrationBusy}
            onClick={() => void generateIllustration()}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--primary)]/35 bg-[var(--primary)]/[0.07] px-2.5 py-1.5 text-[11px] font-medium text-[var(--primary)] transition-colors hover:bg-[var(--primary)]/[0.12] disabled:opacity-50"
          >
            <Sparkles size={12} strokeWidth={2} />
            {illustrationBusy
              ? t("Generating illustration…")
              : illustration
                ? t("New illustration")
                : t("Generate textbook illustration")}
          </button>
        ) : null}

        <span className="ml-auto text-[10px] uppercase tracking-wider text-[var(--muted-foreground)]/50">
          <span>
            {t("This turn")} · {t(visualizationCategory(result))} ·{" "}
          </span>
          <span>{visualizationLabel(result)}</span>
        </span>
        {onSwapVisualization && !hideAnswer ? (
          <select
            value=""
            onChange={(event) => {
              const mode = event.target.value;
              if (mode) onSwapVisualization(mode);
            }}
            aria-label="换一种讲法"
            title="用同一道题换一种渲染器"
            className="shrink-0 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[11px] text-[var(--muted-foreground)] outline-none transition-colors hover:text-[var(--foreground)]"
          >
            <option value="">换一种画法</option>
            {SWAP_RENDER_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        ) : null}
      </div>

      {illustrationError && !illustration ? (
        <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[11px] text-red-600 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-400">
          {illustrationError}
        </p>
      ) : null}

      {/* Code panel — matches the always-dark .md-code-block style used by the
          markdown renderers so a "Show code" toggle inside a chart message
          looks identical to a fenced code block in the assistant response. */}
      {showCode && !hideAnswer && (
        <div className="md-code-block overflow-hidden rounded-xl border border-[var(--border)] bg-[#1f2937]">
          <div className="border-b border-white/10 px-3 py-2 text-[11px] font-medium uppercase tracking-wider text-[#9ca3af]">
            {result.code.language}
          </div>
          <pre className="max-h-80 overflow-auto p-4 text-[13px] leading-relaxed text-[#e5e7eb]">
            <code>{result.code.content}</code>
          </pre>
        </div>
      )}

      {/* Review notes */}
      {result.review.changed && result.review.review_notes && (
        <p className="text-[11px] text-[var(--muted-foreground)]">
          {t("Review")}: {result.review.review_notes}
        </p>
      )}

      {/* Fullscreen overlay — rendered via portal: the message bubble sits
          inside transformed/overflow ancestors (streaming animations, chat
          scroll root), which break position:fixed and put the composer above
          the overlay. document.body has neither problem. */}
      {fullscreen &&
        supportsFullscreen &&
        createPortal(
          <div
            className="fixed inset-0 z-[120] flex flex-col bg-black/85 p-4 backdrop-blur-sm"
            onClick={() => setFullscreen(false)}
          >
            <div className="mb-2 flex shrink-0 items-center justify-between text-white">
              <div className="text-xs uppercase tracking-wider opacity-80">
                {visualizationLabel(result)}
              </div>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setFullscreen(false);
                }}
                className="inline-flex items-center gap-1 rounded-md bg-white/10 px-2.5 py-1.5 text-[11px] font-medium text-white transition-colors hover:bg-white/20"
              >
                <X size={12} strokeWidth={1.8} />
                {t("Close")}
              </button>
            </div>
            {/* m-auto (not items-center/justify-center) so oversized content
                stays scrollable from its start edge instead of clipping. */}
            <div
              className="flex flex-1 overflow-auto rounded-xl bg-[var(--card)] p-6 shadow-2xl"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="dt-viz-fullscreen m-auto w-full max-w-[1600px]">
                <CanvasVisualization
                  result={result}
                  hideAnswer={hideAnswer} illustrationSource={hideAnswer ? undefined : illustrationSource}
                  onRetryGeogebra={
                    onSwapVisualization
                      ? (feedback) => onSwapVisualization("geogebra", feedback)
                      : undefined
                  }
                />
              </div>
            </div>
          </div>,
          document.body,
        )}
      {illustrationFullscreen && illustration
        ? createPortal(
            <div
              className="fixed inset-0 z-[130] flex flex-col bg-black/90 p-4"
              onClick={() => setIllustrationFullscreen(false)}
            >
              <div className="mb-2 flex shrink-0 justify-end">
                <button
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    setIllustrationFullscreen(false);
                  }}
                  className="inline-flex items-center gap-1 rounded-md bg-white/10 px-2.5 py-1.5 text-[11px] font-medium text-white transition-colors hover:bg-white/20"
                >
                  <X size={12} strokeWidth={1.8} />
                  {t("Close")}
                </button>
              </div>
              <div
                className="flex flex-1 overflow-auto"
                onClick={(event) => event.stopPropagation()}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={illustration.url}
                  alt="AI 教材插图"
                  className="m-auto block max-w-full bg-white"
                  draggable={false}
                />
              </div>
            </div>,
            document.body,
          )
        : null}
    </div>
  );
}
