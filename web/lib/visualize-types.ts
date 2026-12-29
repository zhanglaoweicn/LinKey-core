import type { MathAnimatorResult } from "@/lib/math-animator-types";
import { extractMathAnimatorResult } from "@/lib/math-animator-types";

export type VisualizeTextRenderType =
  | "svg"
  | "chartjs"
  | "mermaid"
  | "mindmap"
  | "html";
export type VisualizeManimRenderType = "manim_video" | "manim_image";
export type VisualizeRenderType = string;
export type VisualizeRenderMode = "auto" | (string & {});

export interface VisualizeFormConfig {
  render_mode: VisualizeRenderMode;
  quality: "low" | "medium" | "high";
  style_hint: string;
  /**
   * 生成前是否要求点“确定”。默认 false：系统按题型自动选择并直接生成；
   * 只有想要完全掌控的用户才打开“每次生成前先确认”。
   */
  confirm_before_generate?: boolean;
}

export const DEFAULT_VISUALIZE_CONFIG: VisualizeFormConfig = {
  render_mode: "auto",
  quality: "medium",
  style_hint: "",
  confirm_before_generate: false,
};

/**
 * 可视化默认偏好（跨会话）：自动/固定渲染器 + 是否每次确认。
 * 与“本轮换一种讲法”分开：换一种只影响这一轮，不改默认偏好。
 */
export const VISUALIZE_PREFERENCE_KEY = "linkey.visualize.preference";

export interface VisualizePreference {
  render_mode: VisualizeRenderMode;
  confirm_before_generate: boolean;
}

export function readVisualizePreference(): Partial<VisualizePreference> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(VISUALIZE_PREFERENCE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Partial<VisualizePreference>;
    return {
      render_mode:
        typeof parsed.render_mode === "string" ? parsed.render_mode : undefined,
      confirm_before_generate:
        typeof parsed.confirm_before_generate === "boolean"
          ? parsed.confirm_before_generate
          : undefined,
    };
  } catch {
    return {};
  }
}

export function writeVisualizePreference(pref: VisualizePreference): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(VISUALIZE_PREFERENCE_KEY, JSON.stringify(pref));
  } catch {
    /* 私有模式/配额满：偏好退化为本次会话 */
  }
}

export function buildVisualizeWSConfig(
  cfg: VisualizeFormConfig,
): Record<string, unknown> {
  return {
    render_mode: cfg.render_mode,
    quality: cfg.quality,
    style_hint: cfg.style_hint.trim(),
  };
}

const VISUALIZE_RENDER_LABELS: Record<string, string> = {
  auto: "Auto",
  chartjs: "Chart.js",
  svg: "SVG",
  mermaid: "Mermaid",
  mindmap: "Mind map",
  html: "HTML",
  geogebra: "GeoGebra",
  geometry: "Plane geometry",
  force: "Force diagram",
  plot: "Function graph",
  bar: "Tape diagram",
  venn: "Venn diagram",
  table: "Table / logic grid",
  circuit: "Circuit",
  optics: "Optics",
  "geo-map": "Map / contours",
  magnetism: "Magnetism",
  timeline: "Timeline",
  molecule: "Molecule 3D",
  mechanics: "Projectile motion",
  "function-lab": "Function parameter lab",
  manim_video: "Animation",
  manim_image: "Storyboard",
};

export function isManimRenderType(
  renderType: string,
): renderType is VisualizeManimRenderType {
  return renderType === "manim_video" || renderType === "manim_image";
}

export function summarizeVisualizeConfig(
  cfg: VisualizeFormConfig,
  translate?: (key: string) => string,
): string {
  const label = VISUALIZE_RENDER_LABELS[cfg.render_mode] ?? cfg.render_mode;
  const text = translate ? translate(label) : label;
  if (isManimRenderType(cfg.render_mode)) {
    const qLabel = cfg.quality.charAt(0).toUpperCase() + cfg.quality.slice(1);
    const q = translate ? translate(qLabel) : qLabel;
    return `${text} · ${q}`;
  }
  return text;
}

export interface VisualizerRendererRef {
  id: string;
  version: string;
  target: "native" | "iframe" | "artifact";
  native_renderer: string;
  entry_url: string;
}

export interface VisualizationPayload {
  format: string;
  data: unknown;
}

export interface VisualizationPresentation {
  title: string;
  description: string;
  alt_text: string;
  aspect_ratio: string;
}

export interface TeachingSceneDocument {
  schema_version: string;
  version?: number;
  scene_id: string;
  source?: "visualize" | "video_lesson" | string;
  title?: string;
  subject?: string;
  grade_band?: string;
  language?: string;
  summary?: string;
  model?: Record<string, unknown>;
  parameters?: Array<Record<string, unknown>>;
  visuals?: Array<Record<string, unknown>>;
  steps?: Array<Record<string, unknown>>;
  interactions?: Array<Record<string, unknown>>;
  checks?: Array<Record<string, unknown>>;
  video?: Record<string, unknown> | null;
  metadata?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface VisualizeCanvasResult {
  schema_version: string;
  response: string;
  render_type: string;
  renderer: VisualizerRendererRef;
  payload: VisualizationPayload;
  presentation: VisualizationPresentation;
  interaction: { events: string[] };
  fallback: Record<string, unknown>;
  teaching_scene?: TeachingSceneDocument;
  code: { language: string; content: string };
  analysis: {
    render_type: string;
    description: string;
    data_description: string;
    chart_type: string;
    visual_elements: string[];
    rationale: string;
    engine?: string;
    requested_type?: string;
  };
  review: {
    optimized_code: string;
    changed: boolean;
    review_notes: string;
  };
}

export interface VisualizeManimResult {
  render_type: VisualizeManimRenderType;
  manim: MathAnimatorResult;
}

export type VisualizeResult = VisualizeCanvasResult | VisualizeManimResult;

export function isManimResult(
  result: VisualizeResult,
): result is VisualizeManimResult {
  return isManimRenderType(result.render_type) && "manim" in result;
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object"
    ? (value as Record<string, unknown>)
    : {};
}

function serializePayload(value: unknown): string {
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value ?? "");
  }
}

export function extractVisualizeResult(
  resultMetadata: Record<string, unknown> | undefined,
): VisualizeResult | null {
  if (!resultMetadata) return null;
  const renderType = String(resultMetadata.render_type ?? "").trim();
  if (!renderType) return null;

  if (isManimRenderType(renderType)) {
    const manim = extractMathAnimatorResult(resultMetadata);
    if (!manim) return null;
    return { render_type: renderType, manim };
  }

  const rendererRaw = record(resultMetadata.renderer);
  const payloadRaw = record(resultMetadata.payload);
  const codeRaw = record(resultMetadata.code);
  const analysisRaw = record(resultMetadata.analysis);
  const reviewRaw = record(resultMetadata.review);
  const presentationRaw = record(resultMetadata.presentation);
  const interactionRaw = record(resultMetadata.interaction);
  const teachingSceneRaw = record(resultMetadata.teaching_scene);
  const teachingScene =
    Object.keys(teachingSceneRaw).length > 0
      ? (teachingSceneRaw as TeachingSceneDocument)
      : undefined;

  // v1 envelope is canonical. `code` remains a compatibility source for old
  // saved sessions and Book blocks created before the canvas protocol.
  const payloadData = Object.prototype.hasOwnProperty.call(payloadRaw, "data")
    ? payloadRaw.data
    : codeRaw.content;
  const content = serializePayload(payloadData);
  if (!content.trim()) return null;

  const inferredRenderer =
    renderType === "svg" ||
    renderType === "mermaid" ||
    renderType === "mindmap" ||
    renderType === "chartjs" ||
    renderType === "html" ||
    renderType === "geogebra" ||
    renderType === "circuit" ||
    renderType === "optics" ||
    renderType === "timeline" ||
    renderType === "molecule" ||
    renderType === "mechanics" ||
    renderType === "function-lab"
      ? renderType === "mindmap"
        ? "mermaid"
        : renderType
      : "";

  return {
    schema_version: String(
      resultMetadata.schema_version ?? "deeptutor.visualization/legacy",
    ),
    response: String(resultMetadata.response ?? ""),
    render_type: renderType,
    renderer: {
      id: String(rendererRaw.id ?? renderType),
      version: String(rendererRaw.version ?? "1.0.0"),
      target: (rendererRaw.target === "iframe"
        ? "iframe"
        : rendererRaw.target === "artifact"
          ? "artifact"
          : "native") as VisualizerRendererRef["target"],
      native_renderer: String(rendererRaw.native_renderer ?? inferredRenderer),
      entry_url: String(rendererRaw.entry_url ?? ""),
    },
    payload: {
      format: String(payloadRaw.format ?? codeRaw.language ?? "text/plain"),
      data: payloadData,
    },
    presentation: {
      title: String(presentationRaw.title ?? ""),
      description: String(
        presentationRaw.description ?? analysisRaw.description ?? "",
      ),
      alt_text: String(presentationRaw.alt_text ?? ""),
      aspect_ratio: String(presentationRaw.aspect_ratio ?? ""),
    },
    interaction: {
      events: Array.isArray(interactionRaw.events)
        ? interactionRaw.events.map(String)
        : [],
    },
    fallback: record(resultMetadata.fallback),
    ...(teachingScene ? { teaching_scene: teachingScene } : {}),
    code: {
      language: String(codeRaw.language ?? "text"),
      content,
    },
    analysis: {
      render_type: String(analysisRaw.render_type ?? renderType),
      description: String(analysisRaw.description ?? ""),
      data_description: String(analysisRaw.data_description ?? ""),
      chart_type: String(analysisRaw.chart_type ?? ""),
      visual_elements: Array.isArray(analysisRaw.visual_elements)
        ? analysisRaw.visual_elements.map(String)
        : [],
      rationale: String(analysisRaw.rationale ?? ""),
      engine: analysisRaw.engine ? String(analysisRaw.engine) : undefined,
      requested_type: analysisRaw.requested_type
        ? String(analysisRaw.requested_type)
        : undefined,
    },
    review: {
      optimized_code: String(reviewRaw.optimized_code ?? ""),
      changed: Boolean(reviewRaw.changed),
      review_notes: String(reviewRaw.review_notes ?? ""),
    },
  };
}

/**
 * 旧会话只保存了代码块时，从 assistant content 还原一个最小结果。
 * 2026-12-07：重新打开历史可视化，result event 可能已丢，页面只剩
 * 用户消息和“更多/核对答案”，图与结论都空白；这里让代码块仍能渲染。
 */
export function visualizeResultFromContent(
  content: string,
): VisualizeCanvasResult | null {
  const match = String(content || "").match(/```([a-z0-9_-]+)\s*\n([\s\S]*?)```/i);
  if (!match) return null;
  const language = match[1].toLowerCase();
  const code = match[2].trim();
  if (!code) return null;
  let renderType = language === "mindmap" ? "mermaid" : language;
  // GeoGebra/scene3d/circuit 的落盘内容是 ```json + app_name，不是
  // ```geogebra；旧会话没有 result event 时按 app_name 还原渲染器。
  if (language === "json") {
    try {
      const parsed = JSON.parse(code) as { app_name?: unknown; kind?: unknown };
      const app = String(parsed.app_name || "").toLowerCase();
      const kind = String(parsed.kind || "").toLowerCase();
      if (app === "geometry" || app === "geogebra") renderType = "geogebra";
      else if (app === "scene3d") renderType = "scene3d";
      else if (app === "circuit") renderType = "circuit";
      else if (app === "optics") renderType = "optics";
      else if (app === "geo-map" || kind === "geo-map") renderType = "geo-map";
      else if (app === "magnetism" || kind === "magnetism") renderType = "magnetism";
      else if (app === "timeline" || kind === "timeline") renderType = "timeline";
      else if (app === "molecule" || kind === "molecule") renderType = "molecule";
      else if (app === "mechanics" || kind === "mechanics") renderType = "mechanics";
      else if (app === "function-lab" || kind === "function-lab") renderType = "function-lab";
    } catch {
      return null;
    }
  }
  if (
    ![
      "svg",
      "mermaid",
      "chartjs",
      "html",
      "geogebra",
      "scene3d",
      "circuit",
      "optics",
      "geo-map",
      "magnetism",
      "timeline",
      "molecule",
      "mechanics",
      "function-lab",
    ].includes(renderType)
  ) {
    return null;
  }
  return {
    schema_version: "deeptutor.visualization/legacy",
    response: String(content || ""),
    render_type: renderType,
    renderer: {
      id: renderType,
      version: "1.0.0",
      target: "native",
      native_renderer: renderType,
      entry_url: "",
    },
    payload: { format: language, data: code },
    presentation: {
      title: "",
      description: "",
      alt_text: "",
      aspect_ratio: "",
    },
    interaction: { events: [] },
    fallback: {},
    code: { language, content: code },
    analysis: {
      render_type: renderType,
      description: "",
      data_description: "",
      chart_type: "",
      visual_elements: [],
      rationale: "",
    },
    review: {
      optimized_code: "",
      changed: false,
      review_notes: "",
    },
  };
}
