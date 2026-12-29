// Lesson kit: the only building blocks a video lesson may use. DeepTutor's cream/terracotta palette,
// Lora + Geist type, and restrained motion live here, so the model composes content instead of
// inventing styling. Every component reads the frame from its enclosing <Sequence>.
import React, {createContext, useContext} from "react";
import {AbsoluteFill, Easing, Html5Audio, Sequence, Series, interpolate, useCurrentFrame} from "remotion";
import outline from "./china_outline.json";
import {VOICE} from "./voice";

/** The China outline (rings of [lon, lat]) for the spec-mode map in `figures.tsx`. */
export const chinaOutline = outline;

export const T = {
  paper: "#fdfcf9", paper2: "#f5f2ea", ink: "#1c1816", soft: "#3b3430", muted: "#6d645a",
  rule: "#e6decc", accent: "#b0501e", blue: "#2f5d8a", green: "#3d6b4f",
  serif: "Lora, 'Noto Serif SC', 'Songti SC', 'SimSun', serif",
  sans: "Geist, 'PingFang SC', 'Microsoft YaHei', 'Noto Sans SC', sans-serif",
  mono: "'Geist Mono', ui-monospace, monospace",
};
export const W = 1920, H = 1080;
type Tone = "ink" | "soft" | "accent" | "muted" | "blue" | "green";
const tone = (t: Tone = "ink") => ({ink: T.ink, soft: T.soft, accent: T.accent, muted: T.muted, blue: T.blue, green: T.green}[t]);

const ease = Easing.bezier(0.2, 0.8, 0.2, 1);
/** 0→1 progress that starts `delay` frames into the current Sequence and lasts `dur` frames. */
export function useProgress(delay = 0, dur = 18): number {
  const f = useCurrentFrame();
  return interpolate(f, [delay, delay + Math.max(1, dur)], [0, 1],
    {extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: ease});
}

/** 一个图元淡入用几帧。太短像闪，太长像慢动作。 */
const DRAW_RAMP = 10;
/** 两个图元之间至少隔几帧；挤不下就整块一次画完，而不是让它们堆在末尾。 */
const MIN_DRAW_GAP = 5;
/**
 * 画到窗口的几成就停手。留两成时间给"画好的东西"被看见——
 * 最后一笔正好卡在下一拍开口是观感最差的一种，学生的眼睛还没落到图上，话就翻页了。
 */
const DRAW_FILL = 0.8;

/**
 * 把 `count` 个图元均匀摊进 `window`（Python 按节拍算好的 `[from, to]` 帧区间）。
 * 返回每个图元的出现帧；没有窗口、只有一个图元、或挤不下时返回 `null`
 * ——调用方据此退回"整块一次出现"。
 *
 * 每格占 `span/count`（而不是 `span/(count-1)`）：图元多的块收口更早，
 * 2 个图元的块也不会等到窗口八成才有第二个。
 *
 * 纯算术，不碰 hook：图元数量随 props 变，rules-of-hooks 不允许在这里开循环。
 */
export function drawTimes(window: unknown, count: number): number[] | null {
  const starts = (window as {starts?: unknown} | null)?.starts;
  if (Array.isArray(starts) && starts.length === count && starts.every(Number.isFinite)) return starts;
  if (!Array.isArray(window) || window.length < 2 || count < 2) return null;
  const from = Number(window[0]);
  const to = Number(window[1]);
  if (!Number.isFinite(from) || !Number.isFinite(to)) return null;
  const gap = ((to - from) * DRAW_FILL) / count;
  if (!(gap >= MIN_DRAW_GAP)) return null;
  return Array.from({length: count}, (_, i) => from + gap * i);
}

/** 某个图元此刻的透明度；没排到时刻的图元恒为 1（老课件一字不变）。 */
export function appearAt(frame: number, at: number | undefined): number {
  if (at === undefined || !Number.isFinite(at)) return 1;
  return interpolate(frame, [at, at + DRAW_RAMP], [0, 1],
    {extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: ease});
}

/* ───────────────────────── 元素级指向（spotlight） ──────────────────────
 * Python 把"第几拍到第几帧指着哪个元素"算成 `spotSpans = [[from, to, "point:A"], ...]`，
 * 渲染器只回答一个问题：**这一帧指着的选择器是什么**（没有就是 null）。
 * 有了它，同一个块里被指的图元保持满亮，其余压到 SPOT_DIM——这是"老师指着 F₁"
 * 与"整块打光"的区别；OpenMAIC 的 spotlight 做的也是这件事。
 */
const SPOT_DIM = 0.32;
const SPOT_RAMP = 8;

/** 这一帧生效的选择器；多段重叠时取最后一段（更晚开始的意图更具体）。 */
export function spotAt(spans: unknown, frame: number): {target: string; level: number} | null {
  if (!Array.isArray(spans)) return null;
  let best: {target: string; level: number} | null = null;
  for (const span of spans) {
    if (!Array.isArray(span) || span.length < 3) continue;
    const from = Number(span[0]);
    const to = Number(span[1]);
    if (!Number.isFinite(from) || !Number.isFinite(to) || to <= from) continue;
    if (frame < from - SPOT_RAMP || frame > to + SPOT_RAMP) continue;
    const inn = interpolate(frame, [from, from + SPOT_RAMP], [0, 1],
      {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
    const out = interpolate(frame, [to, to + SPOT_RAMP], [1, 0],
      {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
    const level = Math.min(inn, out);
    if (level > 0) best = {target: String(span[2]), level};  // 后写的覆盖先写的
  }
  return best;
}

/**
 * 某个图元在指向生效时的不透明度：被指的满亮，其余压暗。
 * `lit` 为 true 表示"此刻没有指向"或"指的就是我"。
 */
export function spotOpacity(spot: {target: string; level: number} | null, lit: boolean): number {
  if (!spot) return 1;
  return lit ? 1 : 1 - (1 - SPOT_DIM) * spot.level;
}

/**
 * 这个选择器此刻是否算"被指着"。
 *
 * 指一条边时，它的两个端点也算被指：端点本就是这条边的组成部分，只亮线段
 * 会让线看起来是断开的（第一版截图就是这样）。反向不成立——指一个点时不点亮
 * 它周围的边，那是"解释这个点"和"解释这条边"的区别。
 */
export function isSpotted(target: string | undefined, selector: string): boolean {
  if (!target) return true;
  if (target === selector) return true;
  if (!target.startsWith("segment:") && !target.startsWith("edge:")) return false;
  const [, ends] = target.split(":");
  if (selector.startsWith("point:")) {
    const id = selector.slice("point:".length);
    return ends.split("-").includes(id);
  }
  return false;
}

// ------------------------------------------------------------------ page and text

/** Full-frame paper page. `eyebrow` is the small section label in the top-left corner. */
export const Stage: React.FC<{eyebrow?: string; page?: string; progress?: number; children?: React.ReactNode}> = ({eyebrow, page, progress, children}) => (
  <AbsoluteFill style={{background: T.paper, color: T.ink, fontFamily: T.sans,
    backgroundImage: "linear-gradient(rgba(28,24,22,0.032) 1px, transparent 1px), linear-gradient(90deg, rgba(28,24,22,0.032) 1px, transparent 1px)",
    backgroundSize: "72px 72px", backgroundPosition: "36px 36px"}}>
    {typeof progress === "number" ? (
      <div style={{position: "absolute", left: 0, top: 0, height: 5,
        width: `${Math.max(0, Math.min(1, progress)) * 100}%`, background: T.accent, opacity: 0.72}} />
    ) : null}
    {eyebrow && (
      <div style={{position: "absolute", left: 120, top: 64, display: "flex", alignItems: "center", gap: 12,
        font: `500 25px ${T.sans}`, color: T.muted, letterSpacing: "0.04em"}}>
        <span style={{display: "inline-block", width: 4, height: 26, borderRadius: 2, background: T.accent}} />
        <span style={{maxWidth: 1120, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis"}}>{eyebrow}</span>
      </div>
    )}
    {page && <div style={{position: "absolute", right: 120, top: 62, font: `500 22px ${T.mono}`, color: T.muted,
      background: "rgba(255,255,255,0.78)", border: `1px solid ${T.rule}`, borderRadius: 999, padding: "4px 16px"}}>{page}</div>}
    {children}
  </AbsoluteFill>
);

/** Fades in and rises 14px; wrap any absolutely placed content in it. */
export const Reveal: React.FC<{delay?: number; dur?: number; x?: number; y?: number; w?: number;
  style?: React.CSSProperties; children?: React.ReactNode}> = ({delay = 0, dur = 16, x, y, w, style, children}) => {
  const p = useProgress(delay, dur);
  const placed: React.CSSProperties = x !== undefined || y !== undefined
    ? {position: "absolute", left: x ?? 0, top: y ?? 0, width: w} : {};
  return <div style={{...placed, ...style, opacity: p, transform: `translateY(${(1 - p) * 14}px)`}}>{children}</div>;
};

/** Serif headline with an optional small kicker above it. */
export const Title: React.FC<{kicker?: string; x?: number; y?: number; w?: number; size?: number; delay?: number;
  children?: React.ReactNode}> = ({kicker, x = 120, y = 150, w = 1500, size = 76, delay = 0, children}) => (
  <Reveal x={x} y={y} w={w} delay={delay}>
    {kicker && <div style={{display: "inline-block", font: `600 24px ${T.sans}`, color: T.accent,
      background: "rgba(176,80,30,0.10)", borderRadius: 999, padding: "5px 16px", marginBottom: 14,
      letterSpacing: "0.04em"}}>{kicker}</div>}
    <div style={{font: `500 ${size}px/1.18 ${T.serif}`, color: T.ink, letterSpacing: "0.01em"}}>{children}</div>
  </Reveal>
);

/** Body paragraph. */
export const Body: React.FC<{x: number; y: number; w?: number; size?: number; delay?: number; color?: Tone;
  children?: React.ReactNode}> = ({x, y, w = 760, size = 36, delay = 0, color = "soft", children}) => (
  <Reveal x={x} y={y} w={w} delay={delay}>
    <div style={{font: `400 ${size}px/1.65 ${T.sans}`, color: tone(color)}}>{children}</div>
  </Reveal>
);

/** Inline emphasis inside Body/Title text. */
export const Em: React.FC<{tone?: Tone; children?: React.ReactNode}> = ({tone: t = "accent", children}) => (
  <span style={{color: tone(t), fontWeight: 600}}>{children}</span>
);

/** Inline math in serif italic; use <Frac> for fractions.
 *  Also turns ``2^n`` / ``a_{n-1}`` into real sup/sub, matching the spec prompt. */
const withScripts = (text: string): React.ReactNode => {
  const parts: React.ReactNode[] = [];
  const re = /(\^|_)(\{[^}]*\}|\d+|[A-Za-z])/g;
  let last = 0;
  let key = 0;
  let match: RegExpExecArray | null;
  while ((match = re.exec(text))) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const body = match[2].startsWith("{") ? match[2].slice(1, -1) : match[2];
    parts.push(
      match[1] === "^"
        ? <sup key={`sup-${key++}`} style={{fontSize: "0.62em", lineHeight: 0}}>{body}</sup>
        : <sub key={`sub-${key++}`} style={{fontSize: "0.62em", lineHeight: 0}}>{body}</sub>,
    );
    last = match.index + match[0].length;
  }
  if (last === 0) return text;
  if (last < text.length) parts.push(text.slice(last));
  return <>{parts}</>;
};

export const Formula: React.FC<{size?: number; children?: React.ReactNode}> = ({size, children}) => (
  <span style={{fontFamily: T.serif, fontStyle: "italic", fontSize: size, whiteSpace: "nowrap"}}>
    {typeof children === "string" ? withScripts(children) : children}
  </span>
);
export const Frac: React.FC<{num: React.ReactNode; den: React.ReactNode}> = ({num, den}) => (
  <span style={{display: "inline-flex", flexDirection: "column", alignItems: "center", verticalAlign: "middle",
    fontSize: "0.82em", lineHeight: 1.1, margin: "0 0.15em"}}>
    <span style={{padding: "0 0.2em"}}>{num}</span>
    <span style={{borderTop: "2px solid currentColor", padding: "0 0.2em"}}>{den}</span>
  </span>
);

type SpeechMark = {at: number; end: number; text: string};
type NarrationLine = {at: number; text: React.ReactNode};

/** Count the spoken characters (letters/numbers/CJK) in marks up to and including the active one. */
function spokenCharsAt(marks: SpeechMark[], frame: number, lineAt: number): number {
  let count = 0;
  for (const mark of marks) {
    if (mark.at < lineAt) continue;
    if (mark.at > frame) break;
    for (const ch of String(mark.text || "")) {
      if (/[\p{L}\p{N}]/u.test(ch)) count += 1;
    }
  }
  return count;
}

/** Index in the written caption after consuming `count` spoken characters (punctuation skipped). */
function spokenTextIndex(text: string, count: number): number {
  if (count <= 0) return 0;
  let seen = 0;
  for (let i = 0; i < text.length; i += 1) {
    if (/[\p{L}\p{N}]/u.test(text[i])) {
      if (seen >= count) return i;
      seen += 1;
    }
  }
  return text.length;
}

/** Teacher's spoken line at the bottom of the frame. `lines[i].at` is the frame (inside the Sequence) it starts. */
export const Narration: React.FC<{fit?:boolean; lines: NarrationLine[]; marks?: SpeechMark[]}> = ({fit, lines, marks}) => {
  const f = useCurrentFrame();
  const i = lines.reduce((k, l, j) => (f >= l.at ? j : k), -1);
  if (i < 0) return null;
  const local = f - lines[i].at;
  const p = interpolate(local, [0, 10], [0, 1], {extrapolateRight: "clamp"});
  const text = lines[i].text;
  const units=Array.from(text).reduce((n,ch)=>n+(ch.charCodeAt(0)>255?1:0.56),0);
  const captionSize=Math.max(fit?24:28,Math.min(fit?32:38,Math.floor(1580/Math.max(1,units))));
  let content: React.ReactNode = text;
  if (typeof text === "string" && marks && marks.length) {
    const lineEnd = i + 1 < lines.length ? lines[i + 1].at : Number.POSITIVE_INFINITY;
    const inLine = marks.filter((m) => m.at >= lines[i].at && m.at < lineEnd);
    if (inLine.length) {
      const count = spokenCharsAt(inLine, f, lines[i].at);
      const cut = spokenTextIndex(text, count);
      if (cut > 0 && cut < text.length) {
        content = (
          <>
            <span style={{color: T.accent}}>{text.slice(0, cut)}</span>
            {text.slice(cut)}
          </>
        );
      }
    }
  }
  return (
    <div data-lk-caption="true" style={{position: "absolute", left: 120, right: 120, bottom: fit?64:116, borderTop: `2px solid ${T.rule}`, paddingTop: 22}}>
      <div style={{font:"500 "+captionSize+"px/1.38 "+T.sans, color:T.ink, opacity:p, maxWidth:1640,overflowWrap:"anywhere"}}>{content}</div>
    </div>
  );
};

/** A note card with a left rule; good for a definition, a treaty, or one key fact. */
export const Card: React.FC<{x: number; y: number; w?: number; title?: string; tone?: Tone; delay?: number;
  children?: React.ReactNode}> = ({x, y, w = 560, title, tone: t = "accent", delay = 0, children}) => (
  <Reveal x={x} y={y} w={w} delay={delay}>
    <div style={{background: "#fff", border: `1.5px solid ${T.rule}`, borderLeft: `6px solid ${tone(t)}`, borderRadius: 12,
      padding: "22px 30px", boxShadow: "0 8px 22px rgba(28,24,22,0.05)"}}>
      {title && <div style={{font: `600 30px ${T.sans}`, color: tone(t), marginBottom: 8, letterSpacing: "0.02em"}}>{title}</div>}
      <div style={{font: `400 29px/1.62 ${T.sans}`, color: T.soft}}>{children}</div>
    </div>
  </Reveal>
);

/** A number that counts from `from` to `to`. */
export const Count: React.FC<{from: number; to: number; delay?: number; dur?: number; digits?: number;
  style?: React.CSSProperties}> = ({from, to, delay = 0, dur = 30, digits = 0, style}) => {
  const p = useProgress(delay, dur);
  return <span style={{fontVariantNumeric: "tabular-nums", ...style}}>{(from + (to - from) * p).toFixed(digits)}</span>;
};

// ------------------------------------------------------------------ hand-drawn marks

function wobble(points: [number, number][], seed: number, amp: number): string {
  let s = seed;
  const rnd = () => ((s = (s * 9301 + 49297) % 233280) / 233280 - 0.5) * amp;
  return points.map(([x, y], i) => `${i ? "L" : "M"}${(x + rnd()).toFixed(1)} ${(y + rnd()).toFixed(1)}`).join(" ");
}

/** Draws an underline, circle, or box around a frame region, as if by pen. Coordinates are frame pixels. */
export const Mark: React.FC<{x: number; y: number; w: number; h: number; kind?: "underline" | "circle" | "box";
  delay?: number; dur?: number; tone?: Tone}> = ({x, y, w, h, kind = "underline", delay = 0, dur = 16, tone: t = "accent"}) => {
  const p = useProgress(delay, dur);
  let pts: [number, number][];
  if (kind === "underline") pts = Array.from({length: 9}, (_, i) => [x + (w * i) / 8, y + h + 6 + Math.sin(i) * 2]);
  else if (kind === "box") pts = [[x - 8, y - 8], [x + w + 8, y - 6], [x + w + 6, y + h + 8], [x - 6, y + h + 6], [x - 8, y - 4]];
  else pts = Array.from({length: 34}, (_, i) => {
    const a = (i / 30) * 2 * Math.PI - 0.6;
    return [x + w / 2 + (w / 2 + 18) * Math.cos(a), y + h / 2 + (h / 2 + 14) * Math.sin(a)];
  });
  return (
    <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, pointerEvents: "none"}}>
      <path d={wobble(pts, x * 7 + y, kind === "underline" ? 2 : 4)} pathLength={1} fill="none"
        stroke={tone(t)} strokeWidth={4} strokeLinecap="round" strokeLinejoin="round"
        strokeDasharray={1} strokeDashoffset={1 - p} />
    </svg>
  );
};

/** A gently curved arrow between two frame points, drawn over `dur` frames. */
export const Arrow: React.FC<{from: [number, number]; to: [number, number]; bend?: number; delay?: number; dur?: number;
  tone?: Tone; label?: string}> = ({from, to, bend = 0.18, delay = 0, dur = 18, tone: t = "muted", label}) => {
  const p = useProgress(delay, dur);
  const [x1, y1] = from, [x2, y2] = to;
  const mx = (x1 + x2) / 2 - (y2 - y1) * bend, my = (y1 + y2) / 2 + (x2 - x1) * bend;
  const ang = Math.atan2(y2 - my, x2 - mx);
  const head = (d: number) => `${x2 - 18 * Math.cos(ang + d)},${y2 - 18 * Math.sin(ang + d)}`;
  return (
    <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, pointerEvents: "none"}}>
      <path d={`M${x1} ${y1} Q${mx} ${my} ${x2} ${y2}`} pathLength={1} fill="none" stroke={tone(t)} strokeWidth={3}
        strokeDasharray={1} strokeDashoffset={1 - p} strokeLinecap="round" />
      <polyline points={`${head(0.45)} ${x2},${y2} ${head(-0.45)}`} fill="none" stroke={tone(t)} strokeWidth={3}
        opacity={p > 0.95 ? 1 : 0} strokeLinejoin="round" />
      {label && <text x={mx} y={my - 12} textAnchor="middle" fill={T.muted} opacity={p}
        style={{font: `500 26px ${T.sans}`}}>{label}</text>}
    </svg>
  );
};

// ------------------------------------------------------------------ plots

type PlotCtx = {sx: (x: number) => number; sy: (y: number) => number; x: number; y: number; w: number; h: number;
  xDomain: [number, number]; yDomain: [number, number]};
const PlotContext = createContext<PlotCtx | null>(null);
const usePlot = () => {
  const c = useContext(PlotContext);
  if (!c) throw new Error("Curve/Dots/Cobweb/HLine/VLine/PlotLabel must be inside <Plot>");
  return c;
};

/** Axes in a frame rectangle; children draw in data coordinates. */
export const Plot: React.FC<{x: number; y: number; w: number; h: number; xDomain: [number, number];
  yDomain: [number, number]; xTicks?: number[]; yTicks?: number[]; xLabel?: string; yLabel?: string; delay?: number;
  tickFormat?: (v: number) => string; children?: React.ReactNode}> = (props) => {
  const {x, y, w, h, xDomain, yDomain, xTicks = [], yTicks = [], xLabel, yLabel, delay = 0, children} = props;
  const fmt = props.tickFormat || ((v: number) => String(v));
  const p = useProgress(delay, 20);
  const sx = (v: number) => x + ((v - xDomain[0]) / (xDomain[1] - xDomain[0])) * w;
  const sy = (v: number) => y + h - ((v - yDomain[0]) / (yDomain[1] - yDomain[0])) * h;
  return (
    <PlotContext.Provider value={{sx, sy, x, y, w, h, xDomain, yDomain}}>
      <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, overflow: "visible"}}>
        <g opacity={p}>
          {yTicks.map((v) => <g key={"y" + v}>
            <line x1={x} x2={x + w} y1={sy(v)} y2={sy(v)} stroke={T.rule} strokeWidth={1.5} />
            <text x={x - 16} y={sy(v) + 9} textAnchor="end" fill={T.muted} style={{font: `400 26px ${T.mono}`}}>{fmt(v)}</text>
          </g>)}
          {xTicks.map((v) => <text key={"x" + v} x={sx(v)} y={y + h + 42} textAnchor="middle" fill={T.muted}
            style={{font: `400 26px ${T.mono}`}}>{fmt(v)}</text>)}
          <line x1={x} x2={x + w} y1={y + h} y2={y + h} stroke={T.ink} strokeWidth={2} />
          <line x1={x} x2={x} y1={y} y2={y + h} stroke={T.ink} strokeWidth={2} />
          {xLabel && <text x={x + w} y={y + h + 84} textAnchor="end" fill={T.soft} style={{font: `500 28px ${T.sans}`}}>{xLabel}</text>}
          {yLabel && <text x={x} y={y - 24} fill={T.soft} style={{font: `500 28px ${T.sans}`}}>{yLabel}</text>}
        </g>
        {children}
      </svg>
    </PlotContext.Provider>
  );
};

/** y = fn(x), drawn left to right. */
export const Curve: React.FC<{fn: (x: number) => number; domain?: [number, number]; delay?: number; dur?: number;
  tone?: Tone; width?: number; dashed?: boolean; label?: string; labelAt?: number}> = (props) => {
  const c = usePlot();
  const {fn, delay = 0, dur = 36, tone: t = "ink", width = 4, dashed, label} = props;
  const [a, b] = props.domain || c.xDomain;
  const p = useProgress(delay, dur);
  const pts: string[] = [];
  for (let i = 0; i <= 160; i++) {
    const xv = a + ((b - a) * i) / 160, yv = fn(xv);
    if (Number.isFinite(yv) && yv >= c.yDomain[0] - 1e-9 && yv <= c.yDomain[1] + 1e-9) pts.push(`${c.sx(xv).toFixed(1)},${c.sy(yv).toFixed(1)}`);
  }
  const lx = props.labelAt ?? b;
  return <g>
    <polyline points={pts.join(" ")} pathLength={1} fill="none" stroke={tone(t)} strokeWidth={width}
      strokeDasharray={dashed ? undefined : 1} strokeDashoffset={dashed ? undefined : 1 - p}
      opacity={dashed ? p : 1} strokeLinejoin="round" style={dashed ? {strokeDasharray: "10 8"} : undefined} />
    {label && <text x={c.sx(lx) + 12} y={c.sy(fn(lx)) - 14} fill={tone(t)} opacity={p}
      style={{font: `italic 500 30px ${T.serif}`}}>{label}</text>}
  </g>;
};

/** Points that appear one by one, `every` frames apart, optionally joined and labelled. */
export const Dots: React.FC<{data: [number, number][]; delay?: number; every?: number; tone?: Tone; join?: boolean;
  labels?: (string | null)[]; r?: number}> = ({data, delay = 0, every = 10, tone: t = "accent", join, labels, r = 8}) => {
  const c = usePlot();
  const f = useCurrentFrame();
  const shown = data.filter((_, i) => f >= delay + i * every);
  return <g>
    {join && shown.length > 1 && <polyline points={shown.map(([a, b]) => `${c.sx(a)},${c.sy(b)}`).join(" ")}
      fill="none" stroke={tone(t)} strokeWidth={2.5} opacity={0.55} />}
    {shown.map(([a, b], i) => {
      const k = interpolate(f - (delay + i * every), [0, 8], [0, 1], {extrapolateRight: "clamp"});
      return <g key={i} opacity={k}>
        <circle cx={c.sx(a)} cy={c.sy(b)} r={r * (0.6 + 0.4 * k)} fill={tone(t)} />
        {labels && labels[i] && <text x={c.sx(a)} y={c.sy(b) - 20} textAnchor="middle" fill={T.soft}
          style={{font: `500 24px ${T.mono}`}}>{labels[i]}</text>}
      </g>;
    })}
  </g>;
};

/** Cobweb diagram for x_{n+1} = f(x_n): the staircase between y = f(x) and y = x. */
export const Cobweb: React.FC<{f: (x: number) => number; x0: number; steps: number; delay?: number; every?: number;
  tone?: Tone}> = ({f: fn, x0, steps, delay = 0, every = 14, tone: t = "accent"}) => {
  const c = usePlot();
  const frame = useCurrentFrame();
  const segs: [number, number, number, number][] = [];
  let xv = x0;
  segs.push([xv, c.yDomain[0], xv, fn(xv)]);
  for (let i = 0; i < steps; i++) {
    const yv = fn(xv);
    segs.push([xv, yv, yv, yv]);
    segs.push([yv, yv, yv, fn(yv)]);
    xv = yv;
  }
  return <g>{segs.map(([a, b, cc, d], i) => {
    const k = interpolate(frame - (delay + i * every), [0, every * 0.8], [0, 1],
      {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
    if (k <= 0) return null;
    return <line key={i} x1={c.sx(a)} y1={c.sy(b)} x2={c.sx(a + (cc - a) * k)} y2={c.sy(b + (d - b) * k)}
      stroke={tone(t)} strokeWidth={3} opacity={i === 0 ? 0.6 : 1} strokeDasharray={i === 0 ? "6 6" : undefined} />;
  })}</g>;
};

/** Horizontal / vertical reference line with a label at its end. */
export const HLine: React.FC<{y: number; label?: string; delay?: number; tone?: Tone}> = ({y, label, delay = 0, tone: t = "blue"}) => {
  const c = usePlot();
  const p = useProgress(delay, 18);
  return <g opacity={p}>
    <line x1={c.x} x2={c.x + c.w} y1={c.sy(y)} y2={c.sy(y)} stroke={tone(t)} strokeWidth={2.5} strokeDasharray="10 8" />
    {label && <text x={c.x + c.w - 6} y={c.sy(y) - 14} textAnchor="end" fill={tone(t)} style={{font: `500 28px ${T.sans}`}}>{label}</text>}
  </g>;
};
export const VLine: React.FC<{x: number; label?: string; delay?: number; tone?: Tone}> = ({x, label, delay = 0, tone: t = "blue"}) => {
  const c = usePlot();
  const p = useProgress(delay, 18);
  return <g opacity={p}>
    <line x1={c.sx(x)} x2={c.sx(x)} y1={c.y} y2={c.y + c.h} stroke={tone(t)} strokeWidth={2.5} strokeDasharray="10 8" />
    {label && <text x={c.sx(x) + 10} y={c.y + 30} fill={tone(t)} style={{font: `500 28px ${T.sans}`}}>{label}</text>}
  </g>;
};
/** Text at a data coordinate. */
export const PlotLabel: React.FC<{x: number; y: number; text: string; delay?: number; tone?: Tone; anchor?: "start" | "middle" | "end"}> =
  ({x, y, text, delay = 0, tone: t = "soft", anchor = "start"}) => {
    const c = usePlot();
    const p = useProgress(delay, 14);
    return <text x={c.sx(x)} y={c.sy(y)} textAnchor={anchor} opacity={p} fill={tone(t)}
      style={{font: `500 28px ${T.sans}`}}>{text}</text>;
  };

// ------------------------------------------------------------------ timeline

/** Honest-scale timeline. Events appear one by one; labels alternate above/below the axis. */
export const Timeline: React.FC<{start: number; end: number; x?: number; y?: number; w?: number;
  events: {year: number; label: string; tone?: Tone}[]; eras?: {from: number; to: number; label: string}[];
  delay?: number; every?: number; focus?: number}> = (props) => {
  const {start, end, x = 140, y = 560, w = 1640, events, eras = [], delay = 0, every = 12, focus} = props;
  const f = useCurrentFrame();
  const p = useProgress(delay, 24);
  const sx = (v: number) => x + ((v - start) / (end - start)) * w;
  const step = (end - start) > 60 ? 10 : 5;
  const ticks: number[] = [];
  for (let v = Math.ceil(start / step) * step; v <= end; v += step) ticks.push(v);
  return (
    <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, overflow: "visible"}}>
      {eras.map((e, i) => <g key={"e" + i} opacity={p}>
        <rect x={sx(e.from)} y={y - 250} width={sx(e.to) - sx(e.from)} height={8} rx={4}
          fill={i % 2 ? T.muted : T.accent} opacity={0.35} />
        <text x={sx(e.from)} y={y - 266} fill={T.muted} style={{font: `500 24px ${T.sans}`}}>{e.label}</text>
      </g>)}
      <line x1={x} x2={x + w * p} y1={y} y2={y} stroke={T.ink} strokeWidth={2.5} />
      {ticks.map((v) => <g key={v} opacity={p}>
        <line x1={sx(v)} x2={sx(v)} y1={y} y2={y + 12} stroke={T.muted} strokeWidth={2} />
        <text x={sx(v)} y={y + 46} textAnchor="middle" fill={T.muted} style={{font: `400 24px ${T.mono}`}}>{v}</text>
      </g>)}
      {events.map((e, i) => {
        const k = interpolate(f - (delay + 20 + i * every), [0, 12], [0, 1], {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
        if (k <= 0) return null;
        const up = i % 2 === 0, lift = up ? -(70 + (i % 4 === 0 ? 0 : 60)) : 90 + (i % 4 === 1 ? 0 : 60);
        const hot = focus === e.year || e.tone === "accent";
        const col = hot ? T.accent : tone(e.tone || "ink");
        return <g key={i} opacity={focus !== undefined && !hot ? 0.45 * k : k}>
          <line x1={sx(e.year)} x2={sx(e.year)} y1={y} y2={y + (lift + (up ? 12 : -30)) * k} stroke={col} strokeWidth={1.5} />
          <circle cx={sx(e.year)} cy={y} r={hot ? 10 : 7} fill={col} />
          <text x={sx(e.year)} y={y + lift - (up ? 34 : -8)} textAnchor="middle" fill={col}
            style={{font: `500 24px ${T.mono}`}}>{e.year}</text>
          <text x={sx(e.year)} y={y + lift + (up ? -2 : 40)} textAnchor="middle" fill={hot ? T.accent : T.ink}
            style={{font: `${hot ? 600 : 500} 28px ${T.sans}`}}>{e.label}</text>
        </g>;
      })}
    </svg>
  );
};

// ------------------------------------------------------------------ map

/** Place names the map understands, as [longitude, latitude]. */
export const PLACES: Record<string, [number, number]> = {
  北京: [116.4, 39.9], 天津: [117.2, 39.13], 上海: [121.47, 31.23], 南京: [118.8, 32.06], 广州: [113.26, 23.13],
  香港: [114.17, 22.3], 澳门: [113.54, 22.19], 武昌: [114.31, 30.55], 武汉: [114.31, 30.59], 长沙: [112.94, 28.23],
  南昌: [115.86, 28.68], 瑞金: [116.03, 25.89], 井冈山: [114.17, 26.57], 遵义: [106.93, 27.73], 延安: [109.49, 36.59],
  重庆: [106.55, 29.56], 西安: [108.94, 34.34], 沈阳: [123.43, 41.8], 旅顺: [121.26, 38.81], 大连: [121.61, 38.91],
  威海: [122.12, 37.51], 青岛: [120.38, 36.07], 台北: [121.56, 25.04], 台湾: [120.96, 23.7], 福州: [119.3, 26.08],
  厦门: [118.09, 24.48], 宁波: [121.55, 29.87], 杭州: [120.16, 30.27], 金田: [110.08, 23.39], 桂林: [110.29, 25.27],
  成都: [104.07, 30.57], 昆明: [102.83, 24.88], 贵阳: [106.63, 26.65], 济南: [117.0, 36.65], 太原: [112.55, 37.87],
  哈尔滨: [126.63, 45.75], 长春: [125.32, 43.82], 西柏坡: [114.0, 38.35], 卢沟桥: [116.21, 39.85], 徐州: [117.28, 34.2],
  锦州: [121.13, 41.1], 拉萨: [91.13, 29.65], 乌鲁木齐: [87.62, 43.83], 兰州: [103.83, 36.06], 海口: [110.35, 20.02],
  汕头: [116.68, 23.35], 大渡河: [102.25, 29.25], 赤水: [105.7, 28.58], 吴淞口: [121.5, 31.4], 虎门: [113.67, 22.8],
};
type Where = string | [number, number];

/** China outline with places and routes. `places`/`routes` take names from PLACES or [lon, lat]. */
export const ChinaMap: React.FC<{x?: number; y?: number; h?: number; delay?: number;
  places?: {at: Where; label?: string; delay?: number; tone?: Tone}[];
  routes?: {via: Where[]; delay?: number; dur?: number; tone?: Tone; label?: string}[]}> = (props) => {
  const {x = 880, y = 140, h = 700, delay = 0, places = [], routes = []} = props;
  const f = useCurrentFrame();
  const p = useProgress(delay, 24);
  const [lo0, lo1, la0, la1] = [73, 135.5, 17.5, 54];
  const kx = Math.cos((36 * Math.PI) / 180);
  const s = h / (la1 - la0);
  const pr = ([lon, lat]: [number, number]): [number, number] => [x + (lon - lo0) * kx * s, y + (la1 - lat) * s];
  const at = (w: Where): [number, number] => {
    const ll = typeof w === "string" ? PLACES[w] : w;
    if (!ll) throw new Error(`ChinaMap: unknown place "${w}" (use a PLACES name or [lon, lat])`);
    return pr(ll);
  };
  void lo1;
  return (
    <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, overflow: "visible"}}>
      <g opacity={p}>
        {(outline as number[][][]).map((ring, i) => <polygon key={i} points={ring.map((ll) => pr(ll as [number, number]).join(",")).join(" ")}
          fill={T.paper2} stroke={T.muted} strokeWidth={2} strokeLinejoin="round" />)}
      </g>
      {routes.map((r, i) => {
        const pts = r.via.map(at);
        const k = interpolate(f, [(r.delay ?? delay + 20), (r.delay ?? delay + 20) + (r.dur ?? 40)], [0, 1],
          {extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: ease});
        if (k <= 0) return null;
        const d = pts.map(([a, b], j) => `${j ? "L" : "M"}${a} ${b}`).join(" ");
        const [lx, ly] = pts[Math.floor(pts.length / 2)];
        return <g key={"r" + i}>
          <path d={d} pathLength={1} fill="none" stroke={tone(r.tone || "accent")} strokeWidth={4}
            strokeDasharray={1} strokeDashoffset={1 - k} strokeLinecap="round" strokeLinejoin="round" />
          {r.label && <text x={lx + 14} y={ly - 14} fill={tone(r.tone || "accent")} opacity={k}
            style={{font: `500 26px ${T.sans}`}}>{r.label}</text>}
        </g>;
      })}
      {places.map((pl, i) => {
        const k = interpolate(f, [(pl.delay ?? delay + 20 + i * 8), (pl.delay ?? delay + 20 + i * 8) + 12], [0, 1],
          {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
        if (k <= 0) return null;
        const [a, b] = at(pl.at);
        const col = tone(pl.tone || "ink");
        return <g key={"p" + i} opacity={k}>
          <circle cx={a} cy={b} r={8 + 8 * (1 - k)} fill={col} />
          <text x={a + 16} y={b + 9} fill={col} style={{font: `600 28px ${T.sans}`}}>{pl.label ?? (typeof pl.at === "string" ? pl.at : "")}</text>
        </g>;
      })}
    </svg>
  );
};

// ------------------------------------------------------------------ narrated scenes

/** One scene: `voice` names its narration in the json block, `frames` is the planned length. */
// ------------------------------------------------------------ teaching primitives (2026-11-23)
// 这组图元只做"数学/物理课堂上会用到的画法"：数轴、角、受力、网格、引线标注、对比条。
// 全部帧驱动、颜色取自 T，不引入新依赖；不用它们的旧课件行为不变。

/** 概念配色：同一个概念全片同色，模型只从这里取色。 */
export const CONCEPT = {
  given: T.muted,
  target: T.accent,
  force: T.accent,
  motion: T.blue,
  energy: T.green,
  aux: T.rule,
  error: "#b23a2c",
} as const;
export type ConceptTone = keyof typeof CONCEPT;

/** 版式常量（2026-11-23）：坐标只从这里推导，避免模型随手拍数字导致线与字相撞。 */
export const LAYOUT = {
  textX: 120,
  textW: 760,
  figX: 960,
  figW: 800,
  titleY: 120,
  bodyY: 320,
  bodyBottom: 800,
  captionTop: 860,
  gutter: 40,
  /** 右侧图区的推荐裁剪框 [x, y, w, h]；绘图组件传 clip={LAYOUT.figure}。 */
  figure: [960, 300, 800, 500] as [number, number, number, number],
} as const;

/** 把 [x,y,w,h] 变成 CSS inset 裁剪，线条不会画出指定矩形。 */
const clipStyle = (clip?: readonly [number, number, number, number]) =>
  clip
    ? {clipPath: `inset(${clip[1]}px ${W - clip[0] - clip[2]}px ${H - clip[1] - clip[3]}px ${clip[0]}px)`}
    : undefined;

/** 数轴：刻度 + 标注点 + 可选区间高亮（方程/不等式/数轴上的点）。 */
export const NumberLine: React.FC<{
  x: number; y: number; w: number; min: number; max: number; step?: number;
  points?: {v: number; label?: string; tone?: ConceptTone}[];
  highlight?: [number, number]; delay?: number; dur?: number;
  drawWindow?: unknown;
  clip?: readonly [number, number, number, number];
}> = ({x, y, w, min, max, step = 1, points = [], highlight, delay = 0, dur = 20, drawWindow, clip}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  const span = Math.max(1e-9, max - min);
  const px = (v: number) => x + ((v - min) / span) * w;
  const ticks: number[] = [];
  for (let v = min; v <= max + 1e-9; v += step) ticks.push(Number(v.toFixed(10)));
  const times = drawTimes(drawWindow, Math.max(points.length, 1));
  const labelEvery = ticks.length > 16 ? Math.ceil(ticks.length / 12) : 1;
  return (
    <div style={{position: "absolute", left: 0, top: 0, width: W, height: H, opacity: p, ...clipStyle(clip)}}>
      <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, overflow: "visible"}}>
        {highlight && (
          <g opacity={appearAt(frame, times?.[0])}>
            <rect x={px(highlight[0])} y={y - 14} width={Math.max(0, px(highlight[1]) - px(highlight[0]))}
              height={28} rx={6} fill={T.accent} opacity={0.16} />
            <line x1={px(highlight[0])} x2={px(highlight[1])} y1={y - 14} y2={y - 14}
              stroke={T.accent} strokeWidth={3} opacity={0.65} />
          </g>
        )}
        <line x1={x} y1={y} x2={x + w - 4} y2={y} stroke={T.ink} strokeWidth={3} />
        <polygon points={`${x + w + 12},${y} ${x + w - 8},${y - 9} ${x + w - 8},${y + 9}`} fill={T.ink} />
        {ticks.map((v, i) => (
          <g key={v}>
            <line x1={px(v)} y1={y - 10} x2={px(v)} y2={y + 10} stroke={T.ink} strokeWidth={2} />
            {i % labelEvery === 0 ? (
              <text x={px(v)} y={y + 38} textAnchor="middle" fill={T.muted}
                style={{font: `400 22px ${T.mono}`}}>{v}</text>
            ) : null}
          </g>
        ))}
        {points.map((pt, i) => {
          const k = times ? appearAt(frame, times[i]) : 1;
          if (k <= 0) return null;
          const color = CONCEPT[pt.tone ?? "target"];
          return (
            <g key={`p${i}`} opacity={k}>
              <line x1={px(pt.v)} y1={y - 20} x2={px(pt.v)} y2={y + 12} stroke={color} strokeWidth={2.5} opacity={0.55} />
              <circle cx={px(pt.v)} cy={y} r={9} fill={color} stroke="#fff" strokeWidth={2.5} />
              {pt.label ? (
                <text x={px(pt.v)} y={y - 34} textAnchor="middle"
                  fill={color} style={{font: `600 27px ${T.sans}`, paintOrder: "stroke", stroke: T.paper, strokeWidth: 6}}>
                  {pt.label}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
    </div>
  );
};

/** 角标记：顶点 + 两条射线 + 弧与角度标签（几何/光学/受力角度）。 */
export const AngleMark: React.FC<{
  vertex: [number, number]; from: [number, number]; to: [number, number];
  label?: string; r?: number; tone?: ConceptTone; delay?: number; dur?: number;
  clip?: readonly [number, number, number, number];
}> = ({vertex, from, to, label, r = 92, tone: ct = "motion", delay = 0, dur = 18, clip}) => {
  const p = useProgress(delay, dur);
  const [vx, vy] = vertex;
  const a1 = Math.atan2(from[1] - vy, from[0] - vx);
  const a2 = Math.atan2(to[1] - vy, to[0] - vx);
  let delta = a2 - a1;
  while (delta <= -Math.PI) delta += Math.PI * 2;
  while (delta > Math.PI) delta -= Math.PI * 2;
  const sweep = delta >= 0 ? 1 : 0;
  const sx = vx + Math.cos(a1) * r, sy = vy + Math.sin(a1) * r;
  const ex = vx + Math.cos(a2) * r, ey = vy + Math.sin(a2) * r;
  const mid = a1 + delta / 2;
  const color = CONCEPT[ct];
  return (
    <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, overflow: "visible", opacity: p, ...clipStyle(clip)}}>
      <path d={`M ${sx} ${sy} A ${r} ${r} 0 0 ${sweep} ${ex} ${ey}`} fill="none"
        stroke={color} strokeWidth={3} />
      {label ? (
        <text x={vx + Math.cos(mid) * (r + 38)} y={vy + Math.sin(mid) * (r + 38)} textAnchor="middle"
          style={{font: `500 26px ${T.sans}`, fill: color}}>{label}</text>
      ) : null}
    </svg>
  );
};

/** 受力图：从一点出发的一组力箭头（位移用像素，标签在箭头端）。 */
export const Forces: React.FC<{
  at: [number, number];
  items: {fx: number; fy: number; label?: string; tone?: ConceptTone}[];
  delay?: number; dur?: number;
  clip?: readonly [number, number, number, number];
}> = ({at, items, delay = 0, dur = 20, clip}) => {
  const p = useProgress(delay, dur);
  const [x, y] = at;
  return (
    <div style={{position: "absolute", left: 0, top: 0, width: W, height: H, opacity: p, ...clipStyle(clip)}}>
      <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, overflow: "visible"}}>
        <circle cx={x} cy={y} r={9} fill={T.ink} />
        {items.map((it, i) => {
          const color = CONCEPT[it.tone ?? "force"];
          const tx = x + it.fx, ty = y + it.fy;
          const ang = Math.atan2(ty - y, tx - x);
          const s = 16;
          const a = ang + Math.PI * 0.86, b = ang - Math.PI * 0.86;
          return (
            <g key={`f${i}`}>
              <line x1={x} y1={y} x2={tx} y2={ty} stroke={color} strokeWidth={4} />
              <polygon fill={color} points={[
                `${tx},${ty}`,
                `${tx + Math.cos(a) * s},${ty + Math.sin(a) * s}`,
                `${tx + Math.cos(b) * s},${ty + Math.sin(b) * s}`,
              ].join(" ")} />
              {it.label ? (
                <text x={tx + (it.fx >= 0 ? 14 : -14)} y={ty - 14}
                  textAnchor={it.fx >= 0 ? "start" : "end"}
                  style={{font: `500 26px ${T.sans}`, fill: color}}>{it.label}</text>
              ) : null}
            </g>
          );
        })}
      </svg>
    </div>
  );
};

/** 浅网格：给坐标/函数/实验图一个参照底，可选坐标轴。 */
export const Grid: React.FC<{
  x: number; y: number; w: number; h: number; step?: number; axes?: boolean; delay?: number; dur?: number;
  clip?: readonly [number, number, number, number];
}> = ({x, y, w, h, step = 60, axes = false, delay = 0, dur = 16, clip}) => {
  const p = useProgress(delay, dur);
  const cols: number[] = [];
  for (let gx = 0; gx <= w + 0.5; gx += step) cols.push(gx);
  const rows: number[] = [];
  for (let gy = 0; gy <= h + 0.5; gy += step) rows.push(gy);
  return (
    <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, overflow: "visible", opacity: p * 0.9, ...clipStyle(clip)}}>
      {cols.map((gx) => <line key={`c${gx}`} x1={x + gx} y1={y} x2={x + gx} y2={y + h} stroke={T.rule} strokeWidth={1.5} />)}
      {rows.map((gy) => <line key={`r${gy}`} x1={x} y1={y + gy} x2={x + w} y2={y + gy} stroke={T.rule} strokeWidth={1.5} />)}
      {axes ? (
        <g>
          <line x1={x} y1={y + h / 2} x2={x + w} y2={y + h / 2} stroke={T.ink} strokeWidth={2.5} />
          <line x1={x + w / 2} y1={y} x2={x + w / 2} y2={y + h} stroke={T.ink} strokeWidth={2.5} />
        </g>
      ) : null}
    </svg>
  );
};

/** 引线标注：从图上的点牵一条折线到说明文字（读图/实验标注）。 */
export const Callout: React.FC<{
  at: [number, number]; label: [number, number]; text: string;
  tone?: ConceptTone; delay?: number; dur?: number; maxW?: number;
}> = ({at, label, text, tone: ct = "ink", delay = 0, dur = 18, maxW = 420}) => {
  const p = useProgress(delay, dur);
  const color = ct === "ink" ? T.ink : CONCEPT[ct];
  const [ax, ay] = at, [lx, ly] = label;
  const elbowX = ax + (lx - ax) * 0.55;
  const toRight = lx >= ax;
  return (
    <div style={{position: "absolute", left: 0, top: 0, width: W, height: H, opacity: p}}>
      <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, overflow: "visible"}}>
        <circle cx={ax} cy={ay} r={6} fill={color} />
        <polyline points={`${ax},${ay} ${elbowX},${ly} ${lx},${ly}`} fill="none" stroke={color} strokeWidth={2} />
      </svg>
      <div style={{position: "absolute", left: toRight ? lx + 12 : lx - maxW - 12, top: ly - 26, width: maxW,
        background: T.paper, padding: "6px 10px", borderLeft: `3px solid ${color}`,
        font: `400 26px/1.45 ${T.sans}`, color: T.soft}}>{text}</div>
    </div>
  );
};

/** 对比条：两三个量的横向条形对比（能量、功率、比重）。 */
export const Bars: React.FC<{
  x: number; y: number; w: number; max: number;
  items: {label: string; value: number; tone?: ConceptTone}[];
  barH?: number; gap?: number; unit?: string; delay?: number; dur?: number;
}> = ({x, y, w, max, items, barH = 42, gap = 22, unit = "", delay = 0, dur = 22}) => {
  const p = useProgress(delay, dur);
  const safeMax = Math.max(1e-9, max);
  return (
    <div style={{position: "absolute", left: 0, top: 0, width: W, height: H, opacity: p}}>
      {items.map((it, i) => {
        const top = y + i * (barH + gap);
        const width = Math.max(2, (Math.max(0, it.value) / safeMax) * (w - 260) * (0.2 + 0.8 * p));
        const color = CONCEPT[it.tone ?? "motion"];
        return (
          <div key={`b${i}`}>
            <div style={{position: "absolute", left: x, top, width: 240, textAlign: "right",
              font: `500 26px ${T.sans}`, color: T.soft}}>{it.label}</div>
            <div style={{position: "absolute", left: x + 260, top, width, height: barH,
              background: color, opacity: 0.85, borderRadius: 3}} />
            <div style={{position: "absolute", left: x + 260 + width + 14, top, height: barH,
              display: "flex", alignItems: "center", font: `500 26px ${T.mono}`, color}}>
              {`${it.value}${unit}`}
            </div>
          </div>
        );
      })}
    </div>
  );
};

// ------------------------------------------------------------ chemistry & biology primitives (2026-11-23)

/** 化学式：把字母/括号后的数字排成下标（H2O → H₂O，Ca(OH)2 → Ca(OH)₂）。 */
const ChemFormula: React.FC<{formula: string; size: number; color: string}> = ({formula, size, color}) => {
  const parts: React.ReactNode[] = [];
  const re = /([A-Za-z)\]])(\d+)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let key = 0;
  while ((m = re.exec(formula)) !== null) {
    if (m.index > last) parts.push(<span key={`t${key++}`}>{formula.slice(last, m.index)}</span>);
    parts.push(<span key={`b${key++}`}>{m[1]}</span>);
    parts.push(<sub key={`s${key++}`} style={{fontSize: size * 0.62, lineHeight: 1}}>{m[2]}</sub>);
    last = m.index + m[0].length;
  }
  if (last < formula.length) parts.push(<span key={`t${key++}`}>{formula.slice(last)}</span>);
  return <span style={{font: `500 ${size}px ${T.serif}`, color, whiteSpace: "nowrap"}}>{parts}</span>;
};

/** 化学方程式：反应物 + 条件箭头 + 生成物（配平数字正常大小，化学式自动下标）。 */
function atomRows(left:string[],right:string[]){
  const totals=new Map<string,number[]>();
  for(const [side,list] of [left,right].entries()){
    for(const raw of list){
      const term=raw.normalize("NFKC").replace(/\s/g,"");
      const m=term.match(/^(\d{1,2})?((?:[A-Z][a-z]?\d{0,2})+)$/);
      if(!m || term.length>24)return [];
      const factor=Number(m[1]||1);
      for(const atom of m[2].matchAll(/([A-Z][a-z]?)(\d*)/g)){
        const values=totals.get(atom[1])||[0,0];
        values[side]+=factor*Number(atom[2]||1);
        totals.set(atom[1],values);
      }
    }
  }
  const rows=Array.from(totals);
  return rows.length<=3 && rows.every(([,ns])=>ns.every(n=>n>0&&n<=99))?rows:[];
}

export const ChemEq: React.FC<{
  spotSpans?: unknown; solo?: boolean;
  x: number; y: number;
  left: string[]; right: string[];
  above?: string; below?: string;
  size?: number; delay?: number; dur?: number; color?: string;
}> = ({x, y, left, right, above, below, size = 54, delay = 0, dur = 20, color, spotSpans, solo}) => {
  const cue = spotAt(spotSpans, useCurrentFrame());
  const termsLength = [...left,...right].reduce((n,t)=>n+t.length,0);
  size = Math.min(size,Math.max(24,Math.floor(1300 / Math.max(1,termsLength + 2*(left.length+right.length-2)))));
  const p = useProgress(delay, dur);
  const counts=solo?atomRows(left,right):[];
  const ink = color ?? T.ink;
  const terms = (list: string[], offset: number) => (
    <>
      {list.map((t, i) => (
        <React.Fragment key={`${offset}${i}`}>
          {i > 0 ? <span style={{font: `400 ${size}px ${T.serif}`, color: T.muted, margin: "0 14px"}}>+</span> : null}
          <span data-chem-term={(offset?"right:":"left:")+i} style={{
            borderRadius:10, background:cue?.target===(offset?"right:":"left:")+i
              ? "rgba(250,191,44,"+0.36*cue.level+")":"transparent",
            boxShadow:cue?.target===(offset?"right:":"left:")+i ? "0 0 0 4px rgba(216,143,18,"+cue.level+")":"none"}}>
            <ChemFormula formula={t} size={size} color={ink} />
          </span>
        </React.Fragment>
      ))}
    </>
  );
  return (
    <>
    <div style={{position: "absolute", left: solo?960:x, transform:solo?"translateX(-50%)":undefined, top: y, display: "flex", alignItems: "center", opacity: p}}>
      {terms(left, 0)}
      <span style={{position: "relative", margin: "0 26px", display: "inline-flex", flexDirection: "column",
        alignItems: "center", justifyContent: "center", minWidth: 120}}>
        {above ? <span style={{position: "absolute", top: -size * 0.78, font: `500 ${size * 0.5}px ${T.sans}`,
          color: T.accent, whiteSpace: "nowrap"}}>{above}</span> : null}
        <span style={{font: `400 ${size}px ${T.serif}`, color: ink, lineHeight: 1}}>⟶</span>
        {below ? <span style={{position: "absolute", top: size * 0.62, font: `500 ${size * 0.46}px ${T.sans}`,
          color: T.muted, whiteSpace: "nowrap"}}>{below}</span> : null}
      </span>
      {terms(right, 100)}
    </div>
    {counts.length>0&&<div style={{position:"absolute",left:235,top:y+175,width:1450,display:"flex",gap:26,opacity:p}}>
      {counts.map(([symbol,[l,r]])=><div key={symbol} style={{flex:1,borderRadius:22,background:"#eef4f2",padding:"26px 18px",textAlign:"center",color:ink,fontFamily:T.sans}}>
        <div style={{fontSize:36,fontWeight:600}}>{symbol} 原子数</div>
        <div style={{fontSize:32,marginTop:15}}>左侧 <b style={{color:"#076959",fontSize:52}}>{l}</b>　{l===r?"=":"≠"}　右侧 <b style={{color:"#a74418",fontSize:52}}>{r}</b></div>
      </div>)}
    </div>}
    </>
  );
};

/** 流程：按顺序排列的步骤框与箭头（生物过程/实验步骤/解题流程）。 */
export const Flow: React.FC<{
  x: number; y: number; w?: number;
  steps: {title: string; detail?: string; tone?: ConceptTone}[];
  dir?: "v" | "h"; boxH?: number; gap?: number;
  /** Python 按节拍给的 `[from, to]`：一步一拍地出现，箭头跟着前一步来。 */
  drawWindow?: unknown;
  /** `[[from, to, "step:1"], ...]`：这一帧指哪一步。 */
  spotSpans?: unknown;
  delay?: number; dur?: number;
}> = ({x, y, w = 1500, steps, dir = "v", boxH = 88, gap = 32, drawWindow, spotSpans, delay = 0, dur = 22}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  const times = drawTimes(drawWindow, steps.length);
  const spot = spotAt(spotSpans, frame);
  let timedActive = -1;
  if (times && times.length) {
    for (let i = 0; i < times.length; i++) if (frame >= times[i]) timedActive = i;
  }
  return (
    <div style={{position: "absolute", left: 0, top: 0, width: W, height: H, opacity: p}}>
      {steps.map((s, i) => {
        const color = CONCEPT[s.tone ?? "motion"];
        const left = dir === "v" ? x : x + i * (w / Math.max(1, steps.length) + gap * 0.4);
        const top = dir === "v" ? y + i * (boxH + gap) : y;
        const selector = `step:${i}`;
        const lit = !spot || spot.target === selector;
        const stepOpacity = appearAt(frame, times?.[i]) * spotOpacity(spot, lit);
        const focused = (spot && spot.target === selector) || (!spot && timedActive === i);
        const border = focused ? T.accent : T.rule;
        const pointed = dir === "v" && spot?.target === selector && !!times;
        const age = frame - (times?.[i] ?? frame);
        return (
          <React.Fragment key={`step${i}`}>
            <div style={{position: "absolute", left, top,
              width: dir === "v" ? Math.min(w, 1500) : w / Math.max(1, steps.length),
              minHeight: boxH, border: `1.5px solid ${border}`, borderLeft: `6px solid ${color}`,
              background: focused ? "rgba(176,80,30,0.055)" : "#fff", padding: "12px 20px 12px 74px",
              borderRadius: 10, opacity: stepOpacity, transform: `translateY(${(1 - stepOpacity) * 10}px)`,
              boxShadow: focused ? "0 8px 20px rgba(28,24,22,0.08)" : "0 4px 12px rgba(28,24,22,0.04)"}}>
              {pointed && <div aria-hidden="true" data-flow-pointer={i} style={{
                position: "absolute", left: -32 + 7 * Math.sin(Math.min(1, Math.max(0, age / 22)) * Math.PI),
                top: boxH / 2 - 12, borderTop: "12px solid transparent",
                borderBottom: "12px solid transparent", borderLeft: "19px solid " + T.accent,
                opacity: spot?.level}} />}
              <div style={{position: "absolute", left: 18, top: boxH / 2 - 20, width: 40, height: 40,
                borderRadius: 20, background: focused ? T.accent : "rgba(176,80,30,0.11)", color: focused ? "#fff" : T.accent,
                display: "flex", alignItems: "center", justifyContent: "center",
                font: `600 22px ${T.sans}`}}>{i + 1}</div>
              <div style={{font: `600 28px ${T.sans}`, color: T.ink, lineHeight: 1.25}}>{s.title}</div>
              {s.detail ? <div style={{marginTop: 4, font: `400 23px/1.4 ${T.sans}`, color: T.muted}}>{s.detail}</div> : null}
            </div>
            {i < steps.length - 1 ? (
              <div style={{position: "absolute",
                left: dir === "v" ? left + 36 : left + (w / Math.max(1, steps.length)),
                top: dir === "v" ? top + boxH + 2 : top + boxH / 2,
                font: `400 26px ${T.sans}`, color: T.muted, lineHeight: 1,
                opacity: appearAt(frame, times?.[i + 1])}}>
                {dir === "v" ? "↓" : "→"}
              </div>
            ) : null}
          </React.Fragment>
        );
      })}
    </div>
  );
};

/** 结构标注图：一个主体（椭圆/矩形）+ 若干标注点与引线文字（生物结构/装置）。 */
export const Labeled: React.FC<{
  body: {x: number; y: number; w: number; h: number; shape?: "ellipse" | "rect"; tone?: ConceptTone};
  parts: {at: [number, number]; label: string; side?: "left" | "right"; tone?: ConceptTone}[];
  delay?: number; dur?: number; labelW?: number;
}> = ({body, parts, delay = 0, dur = 22, labelW = 300}) => {
  const p = useProgress(delay, dur);
  const bodyColor = CONCEPT[body.tone ?? "motion"];
  const centerX = body.x + body.w / 2;
  return (
    <div style={{position: "absolute", left: 0, top: 0, width: W, height: H, opacity: p}}>
      <svg width={W} height={H} style={{position: "absolute", left: 0, top: 0, overflow: "visible"}}>
        {body.shape === "rect" ? (
          <rect x={body.x} y={body.y} width={body.w} height={body.h} rx={26}
            fill={bodyColor} fillOpacity={0.08} stroke={bodyColor} strokeWidth={3} />
        ) : (
          <ellipse cx={centerX} cy={body.y + body.h / 2} rx={body.w / 2} ry={body.h / 2}
            fill={bodyColor} fillOpacity={0.08} stroke={bodyColor} strokeWidth={3} />
        )}
        {parts.map((part, i) => {
          const [px, py] = part.at;
          const right = part.side ? part.side === "right" : px >= centerX;
          const color = CONCEPT[part.tone ?? "target"];
          const labelX = right ? body.x + body.w + 40 : body.x - 40 - labelW;
          return (
            <g key={`part${i}`}>
              <circle cx={px} cy={py} r={7} fill={color} />
              <polyline points={`${px},${py} ${labelX},${py}`} fill="none"
                stroke={color} strokeWidth={2} />
            </g>
          );
        })}
      </svg>
      {parts.map((part, i) => {
        const [px, py] = part.at;
        const right = part.side ? part.side === "right" : px >= centerX;
        const color = CONCEPT[part.tone ?? "target"];
        const labelX = right ? body.x + body.w + 40 : body.x - 40 - labelW;
        return (
          <div key={`label${i}`} style={{position: "absolute", left: right ? labelX + 10 : labelX,
            top: py - 20, width: labelW, textAlign: right ? "left" : "right",
            font: `500 25px ${T.sans}`, color}}>{part.label}</div>
        );
      })}
    </div>
  );
};

/** 插图（2026-11-24）：宿主注入 __LK_ILLUSTRATION__（data URI）时显示图片，
 *  否则渲染 children（通常是 Labeled/自绘 SVG 兜底）。孩子看到的永远是已校验的图。 */
export const Illustration: React.FC<{
  x: number; y: number; w: number; h: number;
  children?: React.ReactNode; radius?: number; delay?: number;
  /** 复用同一张图放大局部：zoom>1 时按 focus（0~1 归一化）作为变换原点。 */
  zoom?: number; focus?: [number, number];
}> = ({x, y, w, h, children, radius = 18, delay = 0, zoom = 1, focus = [0.5, 0.5]}) => {
  const p = useProgress(delay, 20);
  const src =
    typeof window !== "undefined"
      ? ((window as unknown as { __LK_ILLUSTRATION__?: string }).__LK_ILLUSTRATION__ || "")
      : "";
  if (!src) return <>{children ?? null}</>;
  // 结构插图带中文标注，缩太小就看不清：小于 760×500 时按最小尺寸画。
  const boxW = Math.max(w, 760);
  const boxH = Math.max(h, 500);
  return (
    <div style={{position: "absolute", left: x, top: y, width: boxW, height: boxH, opacity: p,
      borderRadius: radius, overflow: "hidden", display: "flex", alignItems: "center", justifyContent: "center"}}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt="" style={{maxWidth: "100%", maxHeight: "100%", objectFit: "contain",
        mixBlendMode: "multiply",
        transform: zoom > 1 ? `scale(${zoom})` : undefined,
        transformOrigin: `${Math.round(focus[0] * 100)}% ${Math.round(focus[1] * 100)}%`}} />
    </div>
  );
};

/** 电路元件（2026-11-24）：电池/电阻/灯泡/开关/电流表/电压表 + 导线折线。
 *  坐标为页面像素，元件以 (x,y) 为中心，rot 顺时针 0/90/180/270。 */
export type CircuitPart =
  | {kind: "battery"; id?: string; x: number; y: number; rot?: number; label?: string}
  | {kind: "resistor"; id?: string; x: number; y: number; rot?: number; label?: string}
  | {kind: "lamp"; id?: string; x: number; y: number; rot?: number; label?: string}
  | {kind: "switch"; id?: string; x: number; y: number; rot?: number; closed?: boolean; label?: string}
  | {kind: "meter"; id?: string; x: number; y: number; rot?: number; meter: "A" | "V"; label?: string}
  | {kind: "wire"; points: [number, number][]};

export const Circuit: React.FC<{
  parts: CircuitPart[]; delay?: number; dur?: number; size?: number; showLabels?: boolean;
  /** 放置区域（舞台像素）。省略时铺满整页，保持动画讲解里的旧行为。 */
  x?: number; y?: number; w?: number; h?: number;
  spotSpans?: unknown;
  drawWindow?: unknown;
}> = ({parts, delay = 0, dur = 24, size = 64, showLabels = true, x = 0, y = 0, w = W, h = H, spotSpans, drawWindow}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  const spot = spotAt(spotSpans, frame);
  const stepTimes = drawTimes(drawWindow, parts.length);
  const half = size / 2;
  // 电路坐标是“元件中心”的舞台像素。先收进 viewBox 再缩放进 (x,y,w,h)，
  // 否则 svg 以整页坐标绝对定位，会压住标题（2026-12-08 物理课件实测：
  // 导线穿过“先拆条件”，电表圆圈住文字）。
  const xs: number[] = [];
  const ys: number[] = [];
  for (const part of parts) {
    if (part.kind === "wire") {
      for (const [px, py] of part.points) { xs.push(px); ys.push(py); }
    } else {
      xs.push(part.x); ys.push(part.y);
    }
  }
  const pad = Math.max(48, half + 24);
  const minX = xs.length ? Math.min(...xs) - pad : 0;
  const minY = ys.length ? Math.min(...ys) - pad : 0;
  const vbW = xs.length ? Math.max(...xs) + pad - minX : w;
  const vbH = ys.length ? Math.max(...ys) + pad - minY : h;
  const label = (x: number, y: number, text?: string) =>
    showLabels && text ? (
      <text x={x} y={y - half - 14} textAnchor="middle"
        style={{font: `500 24px ${T.sans}`, fill: T.soft}}>{text}</text>
    ) : null;
  return (
    <svg width={w} height={h} viewBox={`${minX} ${minY} ${vbW} ${vbH}`}
      preserveAspectRatio="xMidYMid meet"
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      {parts.map((part, i) => {
        const at = stepTimes?.[i];
        const appear = drawWindow ? appearAt(frame, at) : 1;
        const drawProgress = drawWindow && at !== undefined
          ? interpolate(frame, [at, at + 14], [0, 1],
              {extrapolateLeft: "clamp", extrapolateRight: "clamp"})
          : p;
        if (part.kind === "wire") {
          const pts = part.points.map(([x, y]) => `${x},${y}`).join(" ");
          const wireOpacity = spotOpacity(spot, !spot);
          return (
            <polyline key={`w${i}`} points={pts} fill="none" stroke={T.ink} strokeWidth={4}
              pathLength={1} strokeDasharray={1} strokeDashoffset={1 - drawProgress} strokeLinejoin="round"
              opacity={wireOpacity} />
          );
        }
        const rot = part.rot ?? 0;
        const pid = part.id || part.label || "";
        const selector = pid ? `part:${pid}` : "";
        const lit = !spot || (selector !== "" && spot.target === selector);
        const hot = Boolean(spot && selector && spot.target === selector);
        const partOpacity = appear * spotOpacity(spot, lit);
        const color = hot ? T.accent : T.ink;
        const transform = `translate(${part.x} ${part.y}) rotate(${rot})`;
        if (part.kind === "battery") {
          return (
            <g key={`b${i}`} transform={transform} opacity={partOpacity}>
              <line x1={-6} y1={-half + 6} x2={-6} y2={half - 6} stroke={color} strokeWidth={5} />
              <line x1={6} y1={-half / 2} x2={6} y2={half / 2} stroke={color} strokeWidth={5} />
              <line x1={-half} y1={0} x2={-6} y2={0} stroke={color} strokeWidth={4} />
              <line x1={6} y1={0} x2={half} y2={0} stroke={color} strokeWidth={4} />
              {label(part.x, part.y, part.label)}
            </g>
          );
        }
        if (part.kind === "resistor") {
          return (
            <g key={`r${i}`} transform={transform} opacity={partOpacity}>
              <rect x={-half + 4} y={-13} width={size - 8} height={26} fill="none" stroke={color} strokeWidth={4} />
              <line x1={-half} y1={0} x2={-half + 4} y2={0} stroke={color} strokeWidth={4} />
              <line x1={half - 4} y1={0} x2={half} y2={0} stroke={color} strokeWidth={4} />
              {label(part.x, part.y, part.label)}
            </g>
          );
        }
        if (part.kind === "lamp") {
          return (
            <g key={`l${i}`} transform={transform} opacity={partOpacity}>
              <circle cx={0} cy={0} r={half - 6} fill="none" stroke={color} strokeWidth={4} />
              <line x1={-(half - 10)} y1={-(half - 10)} x2={half - 10} y2={half - 10} stroke={color} strokeWidth={3} />
              <line x1={-(half - 10)} y1={half - 10} x2={half - 10} y2={-(half - 10)} stroke={color} strokeWidth={3} />
              <line x1={-half} y1={0} x2={-(half - 6)} y2={0} stroke={color} strokeWidth={4} />
              <line x1={half - 6} y1={0} x2={half} y2={0} stroke={color} strokeWidth={4} />
              {label(part.x, part.y, part.label)}
            </g>
          );
        }
        if (part.kind === "switch") {
          const closed = part.closed !== false;
          return (
            <g key={`s${i}`} transform={transform} opacity={partOpacity}>
              <circle cx={-half + 8} cy={0} r={4} fill={color} />
              <circle cx={half - 8} cy={0} r={4} fill={color} />
              <line x1={-half} y1={0} x2={-half + 8} y2={0} stroke={color} strokeWidth={4} />
              <line x1={half - 8} y1={0} x2={half} y2={0} stroke={color} strokeWidth={4} />
              <line x1={-half + 8} y1={0} x2={closed ? half - 8 : half - 16} y2={closed ? 0 : -26}
                stroke={color} strokeWidth={4} />
              {label(part.x, part.y, part.label)}
            </g>
          );
        }
        if (part.kind === "meter") {
          return (
            <g key={`m${i}`} transform={transform} opacity={partOpacity}>
              <circle cx={0} cy={0} r={half - 4} fill="none" stroke={color} strokeWidth={4} />
              <text x={0} y={8} textAnchor="middle" style={{font: `600 28px ${T.sans}`, fill: color}}>{part.meter}</text>
              <line x1={-half} y1={0} x2={-(half - 4)} y2={0} stroke={color} strokeWidth={4} />
              <line x1={half - 4} y1={0} x2={half} y2={0} stroke={color} strokeWidth={4} />
              {label(part.x, part.y, part.label)}
            </g>
          );
        }
        return null;
      })}
    </svg>
  );
};

/* ─────────────────────── 光学：透镜 / 平面镜 / 折射（2026-11-24） ─────────
 * 与动画讲解的 optics 同一套物理口径：模型只给 u/f/h/n/i，成像位置与三条
 * 特殊光线由组件算。视频里的价值是"每一步都能被旁白指到"：先给已知条件，
 * showAnswer={false} 时不画像、不画光线，讲到关键一步再切到 showAnswer。
 */
export type OpticsScene = "lens" | "mirror" | "refraction";
type OptPt = [number, number];
type OptView = {x: (v: number) => number; y: (v: number) => number; scale: number};

const optFit = (points: OptPt[]): OptView => {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const bw = Math.max(maxX - minX, 1e-6), bh = Math.max(maxY - minY, 1e-6);
  const scale = Math.min((720 - 104) / bw, (400 - 104) / bh);
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
  return {x: (v) => 360 + (v - cx) * scale, y: (v) => 200 - (v - cy) * scale, scale};
};

const OptSeg: React.FC<{a: OptPt; b: OptPt; view: OptView; color?: string; dashed?: boolean; width?: number;
  opacity?: number}> =
  ({a, b, view, color = T.ink, dashed = false, width = 2.4, opacity}) => (
    <line x1={view.x(a[0])} y1={view.y(a[1])} x2={view.x(b[0])} y2={view.y(b[1])}
      stroke={color} strokeWidth={width} strokeLinecap="round" strokeDasharray={dashed ? "8 7" : undefined}
      opacity={opacity} />
  );

const OptLabel: React.FC<{at: OptPt; text: string; view: OptView; dy?: number; color?: string;
  anchor?: "start" | "middle" | "end"; size?: number}> =
  ({at, text, view, dy = -8, color = T.muted, anchor = "middle", size = 21}) => (
    <text x={view.x(at[0])} y={view.y(at[1]) + dy} textAnchor={anchor}
      style={{font: `500 ${size}px ${T.sans}`, fill: color}}>{text}</text>
  );

const OptArrow: React.FC<{x: number; y0: number; y1: number; color: string; dashed?: boolean}> =
  ({x, y0, y1, color, dashed}) => {
    if (Math.abs(y1 - y0) < 1) return null;
    const dir = y1 < y0 ? -1 : 1;
    const base = y1 - dir * 12;
    return (
      <g stroke={color} fill={color} strokeWidth={3}>
        <line x1={x} y1={y0} x2={x} y2={base} strokeDasharray={dashed ? "8 7" : undefined} />
        <polygon points={`${x},${y1} ${x - 6},${base} ${x + 6},${base}`} stroke="none" />
      </g>
    );
  };

export const Optics: React.FC<{
  x: number; y: number; w: number; h: number;
  scene: OpticsScene;
  lens?: "convex" | "concave";
  focal?: number;
  objectDistance?: number;
  objectHeight?: number;
  mirrorHeight?: number;
  n1?: number;
  n2?: number;
  incidence?: number;
  /** false = 只画已知条件（讲"先想一想"那一幕时用） */
  showAnswer?: boolean;
  /** Python 按节拍给的 `[from, to]`：一条光线一拍，画完才轮到像。 */
  drawWindow?: unknown;
  /** `[[from, to, "ray:1" | "image"], ...]`：这一帧指哪条光线、或指像。 */
  spotSpans?: unknown;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, scene, lens = "convex", focal = 10, objectDistance = 30, objectHeight = 4,
  mirrorHeight, n1 = 1, n2 = 1.33, incidence = 45, showAnswer = true, drawWindow, spotSpans, delay = 0, dur = 20}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  const show = showAnswer;
  // 元素级指向：指某条光线时其余光线退后，指"像"时所有光线退后而像保持满亮。
  // 光线下标就是 drawWindow 用的那个顺序（画出来第几笔就是 ray:几）。
  const spot = spotAt(spotSpans, frame);
  const rayOpacity = (index: number) =>
    spotOpacity(spot, !spot || spot.target === `ray:${index}`);
  const imageOpacity = () => spotOpacity(spot, !spot || spot.target === "image");
  const rayWidth = (index: number) => (spot && spot.target === `ray:${index}` ? 4 : 2.6);

  let view: OptView;
  let body: React.ReactNode;

  if (scene === "lens") {
    const fMag = Math.abs(focal) || 10;
    const f = lens === "concave" ? -fMag : fMag;
    const u = Math.max(objectDistance, 1e-6);
    const h0 = Math.max(objectHeight, 1e-6);
    const unit = Math.max(u, fMag, 1);
    const denom = u - f;
    const degenerate = Math.abs(denom) < 1e-6;
    const v = degenerate ? Number.NaN : (u * f) / denom;
    const imgH = degenerate ? Number.NaN : (-v / u) * h0;
    const real = Number.isFinite(v) && v > 0;
    const lensH = Math.max(h0, Math.abs(imgH), unit * 0.45);
    const xRight = Number.isFinite(v) ? Math.max(v, 0, unit * 0.8) + unit * 0.35 : unit * 1.15;
    const xLeft = Math.min(-u, 0, f, -fMag) - unit * 0.18;
    const rays: Array<{a: OptPt; b: OptPt; color: string; dashed?: boolean}> = [];
    const push = (a: OptPt, b: OptPt, color: string, dashed?: boolean) => rays.push({a, b, color, dashed});

    const s1 = -h0 / f;
    push([-u, h0], [0, h0], T.accent);
    push([0, h0], [xRight, h0 + s1 * xRight], T.accent);
    push([-u, h0], [0, 0], T.blue);
    push([0, 0], [xRight, (-h0 / u) * xRight], T.blue);
    let y3: number | null = null;
    if (f > 0 && u > f * 1.02) {
      const candidate = (-h0 * f) / (u - f);
      if (Math.abs(candidate) <= lensH * 1.15) {
        y3 = candidate;
        push([-u, h0], [0, y3], T.green);
        push([0, y3], [xRight, y3], T.green);
      }
    }
    if (Number.isFinite(v) && v < 0) {
      push([0, h0], [v, imgH], T.muted, true);
      push([0, 0], [v, imgH], T.muted, true);
      if (y3 !== null) push([0, y3], [v, imgH], T.muted, true);
    }

    const bbox: OptPt[] = [[xLeft, 0], [xRight, 0], [0, lensH], [0, -lensH],
      [-u, 0], [-u, h0], [-fMag, 0], [fMag, 0], ...rays.flatMap((r) => [r.a, r.b])];
    if (Number.isFinite(v)) bbox.push([v, 0], [v, imgH]);
    view = optFit(bbox);
    const lx = view.x(0), lensTop = view.y(lensH), lensBottom = view.y(-lensH), lensMid = view.y(0);
    const bulge = Math.min(28, Math.max(12, lensH * view.scale * 0.09));
    // 光线一条一拍，像排在最后——"三条光线画完才谈像在哪"就是这个顺序。
    const rayTimes = drawTimes(drawWindow, rays.length + 1);
    body = (
      <>
        <line x1={view.x(xLeft)} y1={lensMid} x2={view.x(xRight)} y2={lensMid}
          stroke={T.muted} strokeWidth={1.6} strokeDasharray="12 9" opacity={0.65} />
        {[-fMag, fMag].map((fx) => (
          <g key={fx}>
            <circle cx={view.x(fx)} cy={lensMid} r={4} fill={T.muted} />
            <OptLabel at={[fx, 0]} text={fx < 0 ? "F" : "F′"} view={view}
              dy={fx < 0 ? 28 : -14} color={T.muted} />
          </g>
        ))}
        {f > 0 ? (
          <path d={`M ${lx} ${lensTop} C ${lx + bulge} ${(lensTop + lensMid) / 2} ${lx + bulge} ${(lensMid + lensBottom) / 2} ${lx} ${lensBottom}
            C ${lx - bulge} ${(lensMid + lensBottom) / 2} ${lx - bulge} ${(lensTop + lensMid) / 2} ${lx} ${lensTop} Z`}
            fill={T.accent} fillOpacity={0.1} stroke={T.accent} strokeWidth={3} />
        ) : (
          <path d={`M ${lx - 13} ${lensTop} Q ${lx + 10} ${lensMid} ${lx - 13} ${lensBottom}
            L ${lx + 13} ${lensBottom} Q ${lx - 10} ${lensMid} ${lx + 13} ${lensTop} Z`}
            fill={T.accent} fillOpacity={0.08} stroke={T.accent} strokeWidth={3} />
        )}
        {show ? rays.map((r, i) => (
          <OptSeg key={i} a={r.a} b={r.b} view={view} color={r.color} dashed={r.dashed} width={rayWidth(i)}
            opacity={appearAt(frame, rayTimes?.[i]) * rayOpacity(i)} />
        )) : null}
        <OptArrow x={view.x(-u)} y0={view.y(0)} y1={view.y(h0)} color={T.ink} />
        <OptLabel at={[-u, h0]} text="物" view={view} dy={-16} color={T.ink} />
        {show && Number.isFinite(v) && Number.isFinite(imgH) && Math.abs(imgH) > 1e-6 ? (
          <g opacity={appearAt(frame, rayTimes?.[rays.length]) * imageOpacity()}>
            <OptArrow x={view.x(v)} y0={view.y(0)} y1={view.y(imgH)} color={real ? T.accent : T.muted} dashed={!real} />
            <OptLabel at={[v, imgH]} text={real ? "实像" : "虚像"} view={view}
              dy={imgH > 0 ? -16 : 30} color={real ? T.accent : T.muted} />
          </g>
        ) : null}
        {!show ? (
          <text x={360} y={388} textAnchor="middle" style={{font: `500 22px ${T.sans}`, fill: T.muted}}>
            先画出三条特殊光线，再核对结论
          </text>
        ) : degenerate ? (
          <text x={360} y={388} textAnchor="middle" style={{font: `500 22px ${T.sans}`, fill: T.muted}}>
            物在焦点上：出射光线互相平行，不成像
          </text>
        ) : null}
      </>
    );
  } else if (scene === "mirror") {
    const u = Math.max(objectDistance, 1e-6);
    const h0 = Math.max(objectHeight, 1e-6);
    const mh = Math.max(mirrorHeight ?? h0 * 2.6, h0 * 1.4);
    const rays: Array<{a: OptPt; b: OptPt; color: string; dashed?: boolean}> = [];
    const push = (a: OptPt, b: OptPt, color: string, dashed?: boolean) => rays.push({a, b, color, dashed});
    const hits = [h0 * 0.05, -h0 * 0.35];
    const xLeft = Math.min(-u, 0) - u * 0.55;
    const xRight = u + u * 0.35;
    hits.forEach((hitY, i) => {
      push([-u, h0], [0, hitY], i === 0 ? T.accent : T.blue);
      const dy = (hitY - h0) / u;
      push([0, hitY], [xLeft, hitY + dy * Math.abs(xLeft)], i === 0 ? T.accent : T.blue);
      push([0, hitY], [u, h0], T.muted, true);
    });
    view = optFit([[-u, 0], [-u, h0], [u, 0], [u, h0], [0, mh], [0, -mh],
      [xLeft, -mh], [xLeft, mh], [xRight, 0], ...rays.flatMap((r) => [r.a, r.b])]);
    const mx = view.x(0);
    const rayTimes = drawTimes(drawWindow, rays.length + 1);
    body = (
      <>
        <line x1={view.x(xLeft)} y1={view.y(0)} x2={mx} y2={view.y(0)} stroke={T.muted} strokeWidth={1.6} strokeDasharray="12 9" opacity={0.6} />
        <line x1={view.x(xRight)} y1={view.y(0)} x2={mx} y2={view.y(0)} stroke={T.muted} strokeWidth={1.6} strokeDasharray="12 9" opacity={0.6} />
        <line x1={mx} y1={view.y(mh)} x2={mx} y2={view.y(-mh)} stroke={T.ink} strokeWidth={4} />
        {Array.from({length: 8}, (_, i) => {
          const yy = view.y(mh) + ((view.y(-mh) - view.y(mh)) * (i + 0.5)) / 8;
          return <line key={i} x1={mx} y1={yy} x2={mx + 18} y2={yy + 14} stroke={T.ink} strokeWidth={1.8} opacity={0.65} />;
        })}
        {show ? rays.map((r, i) => <OptSeg key={i} a={r.a} b={r.b} view={view} color={r.color} dashed={r.dashed} width={rayWidth(i)}
          opacity={appearAt(frame, rayTimes?.[i]) * rayOpacity(i)} />) : null}
        <OptArrow x={view.x(-u)} y0={view.y(0)} y1={view.y(h0)} color={T.ink} />
        <OptLabel at={[-u, h0]} text="物" view={view} dy={-16} color={T.ink} />
        {show ? (
          <g opacity={appearAt(frame, rayTimes?.[rays.length]) * imageOpacity()}>
            <OptArrow x={view.x(u)} y0={view.y(0)} y1={view.y(h0)} color={T.muted} dashed />
            <OptLabel at={[u, h0]} text="虚像" view={view} dy={-16} color={T.muted} />
          </g>
        ) : (
          <text x={360} y={388} textAnchor="middle" style={{font: `500 22px ${T.sans}`, fill: T.muted}}>
            先画出两条反射光线，再核对像的位置
          </text>
        )}
      </>
    );
  } else {
    const r1 = Math.max(n1, 1e-6), r2 = Math.max(n2, 1e-6);
    const inc = Math.min(Math.max(incidence, 0), 89);
    const rad = (d: number) => (d * Math.PI) / 180;
    const sinR = (r1 * Math.sin(rad(inc))) / r2;
    const total = sinR > 1;
    const refr = total ? inc : (Math.asin(sinR) * 180) / Math.PI;
    const L = 10;
    const origin: OptPt = [0, 0];
    const start: OptPt = [-L * Math.sin(rad(inc)), L * Math.cos(rad(inc))];
    const end: OptPt = total ? [L * Math.sin(rad(inc)), L * Math.cos(rad(inc))]
      : [L * Math.sin(rad(refr)), -L * Math.cos(rad(refr))];
    view = optFit([start, origin, end, [0, L], [0, -L], [-L * 0.6, 0], [L * 0.6, 0]]);
    const ox = view.x(0), oy = view.y(0);
    const rayTimes = drawTimes(drawWindow, 2);
    body = (
      <>
        <line x1={view.x(-L * 0.62)} y1={oy} x2={view.x(L * 0.62)} y2={oy} stroke={T.ink} strokeWidth={3} />
        <line x1={ox} y1={view.y(L)} x2={ox} y2={view.y(-L)} stroke={T.muted} strokeWidth={2} strokeDasharray="10 8" />
        <line x1={view.x(start[0])} y1={view.y(start[1])} x2={ox} y2={oy} stroke={T.accent} strokeWidth={rayWidth(0)}
          strokeLinecap="round" opacity={appearAt(frame, rayTimes?.[0]) * rayOpacity(0)} />
        {show ? (
          <line x1={ox} y1={oy} x2={view.x(end[0])} y2={view.y(end[1])}
            stroke={total ? T.accent : T.blue} strokeWidth={rayWidth(1)} strokeLinecap="round"
            opacity={appearAt(frame, rayTimes?.[1]) * rayOpacity(1)} />
        ) : null}
        <OptLabel at={[0, L * 0.92]} text={`介质 1  n₁=${r1}`} view={view} dy={-10} anchor="start" />
        <OptLabel at={[0, -L * 0.82]} text={`介质 2  n₂=${r2}`} view={view} dy={26} anchor="start" />
        <OptLabel at={[-L * 0.13, L * 0.26]} text="i" view={view} dy={-6} color={T.accent} />
        {show ? (
          <g opacity={appearAt(frame, rayTimes?.[1])}>
            <OptLabel at={[L * 0.14, -L * 0.24]} text={total ? "i′" : "r"} view={view} dy={18} color={total ? T.accent : T.blue} />
          </g>
        ) : null}
        {!show ? (
          <text x={360} y={388} textAnchor="middle" style={{font: `500 22px ${T.sans}`, fill: T.muted}}>
            先用 n₁ sin i = n₂ sin r 判断折射角
          </text>
        ) : total ? (
          <text x={360} y={388} textAnchor="middle" style={{font: `500 22px ${T.sans}`, fill: T.muted}}>
            发生全反射：光线全部返回介质 1
          </text>
        ) : null}
      </>
    );
  }

  return (
    <svg width={w} height={h} viewBox="0 0 720 400"
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      <rect x={0} y={0} width={720} height={400} fill="none" />
      {body}
    </svg>
  );
};

/* ─────────────────────── 树状图 / 微观粒子 / 遗传系谱（2026-11-24） ─────
 * 与动画线的 tree / particle / pedigree 同一套 spec 口径：模型只报结构，
 * 布局、连线、元素颜色、系谱符号由组件决定。视频里三者的共同价值是
 * "讲到哪一层，哪一层就在画面上"，所以都支持 delay/dur 淡入。
 */
export type TreeBranch = {
  label: string;
  probability?: string | number;
  outcome?: string;
  children?: TreeBranch[];
};

const TREE_ROW = 64;
const TREE_COL = 210;
const TREE_PAD = 44;
const TREE_ROOT = 70;

const treeLeafCount = (node: TreeBranch): number =>
  node.children?.length ? node.children.reduce((sum, child) => sum + treeLeafCount(child), 0) : 1;

const treeDepth = (nodes: TreeBranch[], depth = 1): number =>
  nodes.reduce((best, node) => (node.children?.length ? Math.max(best, treeDepth(node.children, depth + 1)) : Math.max(best, depth)), 1);

export const Tree: React.FC<{
  x: number; y: number; w: number; h: number;
  levels?: string[];
  branches: TreeBranch[];
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, levels = [], branches, delay = 0, dur = 20}) => {
  const p = useProgress(delay, dur);
  const leaves = Math.max(1, branches.reduce((sum, branch) => sum + treeLeafCount(branch), 0));
  const depth = treeDepth(branches);
  const width = TREE_PAD * 2 + TREE_ROOT + depth * TREE_COL + 160;
  const height = TREE_PAD * 2 + leaves * TREE_ROW;
  const positions = new Map<TreeBranch, {x: number; y: number}>();
  let cursor = TREE_PAD;
  const place = (node: TreeBranch, level: number): number => {
    const px = TREE_PAD + TREE_ROOT + level * TREE_COL;
    if (!node.children?.length) {
      const py = cursor + TREE_ROW / 2;
      cursor += TREE_ROW;
      positions.set(node, {x: px, y: py});
      return py;
    }
    const start = cursor;
    node.children.forEach((child) => place(child, level + 1));
    const py = (start + cursor) / 2;
    positions.set(node, {x: px, y: py});
    return py;
  };
  branches.forEach((branch) => place(branch, 0));
  const topYs = branches.map((branch) => positions.get(branch)?.y).filter((v): v is number => v !== undefined);
  const rootY = topYs.length ? topYs.reduce((sum, v) => sum + v, 0) / topYs.length : TREE_PAD;
  const edges: Array<{from: TreeBranch; to: TreeBranch}> = [];
  const walk = (node: TreeBranch) => {
    for (const child of node.children ?? []) {
      edges.push({from: node, to: child});
      walk(child);
    }
  };
  branches.forEach(walk);

  return (
    <svg width={w} height={h} viewBox={`0 0 ${width} ${height}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      {levels.slice(0, depth).map((level, index) => (
        <text key={`lv-${index}`} x={TREE_PAD + TREE_ROOT + index * TREE_COL} y={24} textAnchor="middle"
          style={{font: `500 22px ${T.sans}`, fill: T.muted}}>{level}</text>
      ))}
      <circle cx={TREE_PAD} cy={rootY} r={5} fill={T.ink} />
      {branches.map((branch, index) => {
        const target = positions.get(branch);
        if (!target) return null;
        const lx = target.x - 18;
        const ly = target.y + (target.y >= rootY ? 30 : -20);
        const text = branch.probability !== undefined ? `${branch.label} ${branch.probability}` : branch.label;
        return (
          <g key={`root-${index}`}>
            <line x1={TREE_PAD + 6} y1={rootY} x2={target.x - 10} y2={target.y}
              stroke={T.ink} strokeWidth={2.4} opacity={0.6} />
            <text x={lx} y={ly} textAnchor="end"
              style={{font: `500 22px ${T.sans}`, fill: T.ink, paintOrder: "stroke", stroke: T.paper, strokeWidth: 6}}>
              {text}
            </text>
          </g>
        );
      })}
      {edges.map(({from, to}, index) => {
        const a = positions.get(from);
        const b = positions.get(to);
        if (!a || !b) return null;
        return <line key={`e-${index}`} x1={a.x + 10} y1={a.y} x2={b.x - 10} y2={b.y}
          stroke={T.ink} strokeWidth={2.4} strokeLinecap="round" opacity={0.65} />;
      })}
      {edges.map(({from, to}, index) => {
        const a = positions.get(from);
        const b = positions.get(to);
        if (!a || !b) return null;
        const lx = b.x - 18;
        const ly = b.y + (b.y >= a.y ? 30 : -20);
        const text = to.probability !== undefined ? `${to.label} ${to.probability}` : to.label;
        return (
          <text key={`l-${index}`} x={lx} y={ly} textAnchor="end"
            style={{font: `500 22px ${T.sans}`, fill: T.ink, paintOrder: "stroke", stroke: T.paper, strokeWidth: 6}}>
            {text}
          </text>
        );
      })}
      {Array.from(positions.entries()).map(([node, pos], index) => (
        <circle key={`n-${index}`} cx={pos.x} cy={pos.y} r={5} fill={T.ink} />
      ))}
      {Array.from(positions.entries()).map(([node, pos], index) =>
        !node.children?.length && node.outcome ? (
          <text key={`o-${index}`} x={pos.x + 22} y={pos.y + 7}
            style={{font: `600 21px ${T.sans}`, fill: T.accent}}>{node.outcome}</text>
        ) : null,
      )}
    </svg>
  );
};

export type ParticleAtom = {element: string; x: number; y: number; charge?: string; label?: string};
export type ParticleBond = {from: number; to: number; order?: 1 | 2 | 3; dashed?: boolean};

const PARTICLE_COLORS: Record<string, {fill: string; text: string}> = {
  H: {fill: "#eee9df", text: "#1c1816"},
  C: {fill: "#3b3430", text: "#fdfcf9"},
  N: {fill: "#2f5d8a", text: "#fdfcf9"},
  O: {fill: "#b93b2e", text: "#fdfcf9"},
  F: {fill: "#2f7f78", text: "#fdfcf9"},
  Na: {fill: "#6b4f9e", text: "#fdfcf9"},
  Mg: {fill: "#7c4d9e", text: "#fdfcf9"},
  Al: {fill: "#5b4a8a", text: "#fdfcf9"},
  Si: {fill: "#4b5563", text: "#fdfcf9"},
  P: {fill: "#b45309", text: "#fdfcf9"},
  S: {fill: "#b08a1e", text: "#1c1816"},
  Cl: {fill: "#3d6b4f", text: "#fdfcf9"},
  K: {fill: "#6d4b9a", text: "#fdfcf9"},
  Ca: {fill: "#8b5b9e", text: "#fdfcf9"},
  Fe: {fill: "#9a5b2a", text: "#fdfcf9"},
  Cu: {fill: "#a8572e", text: "#fdfcf9"},
  e: {fill: "#6d645a", text: "#fdfcf9"},
};

export const Particle: React.FC<{
  x: number; y: number; w: number; h: number;
  atoms: ParticleAtom[];
  bonds?: ParticleBond[];
  spotSpans?: unknown;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, atoms, bonds = [], spotSpans, delay = 0, dur = 20}) => {
  const cue = spotAt(spotSpans, useCurrentFrame());
  const spot = cue?.target === 'body' ? null : cue;
  const p = useProgress(delay, dur);
  const R = 28;
  const xs = atoms.map((atom) => atom.x);
  const ys = atoms.map((atom) => atom.y);
  const minX = Math.min(...xs) - R - 48;
  const maxX = Math.max(...xs) + R + 48;
  const minY = Math.min(...ys) - R - 48;
  const maxY = Math.max(...ys) + R + 48;
  return (
    <svg width={w} height={h} viewBox={`${minX} ${minY} ${Math.max(maxX - minX, 120)} ${Math.max(maxY - minY, 100)}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      {bonds.map((bond, index) => {
        const a = atoms[bond.from];
        const b = atoms[bond.to];
        if (!a || !b) return null;
        const order = Math.min(Math.max(bond.order ?? 1, 1), 3);
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const len = Math.hypot(dx, dy) || 1;
        const nx = -dy / len;
        const ny = dx / len;
        const active = !bond.dashed && spot?.target === `order:${order}`;
        const offsets = order === 1 ? [0] : order === 2 ? [-6, 6] : [-9, 0, 9];
        return offsets.map((offset, i) => (
          <line key={`b-${index}-${i}`} x1={a.x + nx * offset} y1={a.y + ny * offset}
            x2={b.x + nx * offset} y2={b.y + ny * offset}
            data-bond-focus={active ? order : undefined}
            stroke={active ? T.accent : T.ink} strokeWidth={active ? 6 : 4} strokeLinecap="round"
            strokeDasharray={bond.dashed ? "9 8" : undefined} opacity={0.75} />
        ));
      })}
      {atoms.map((atom, index) => {
        const style = PARTICLE_COLORS[atom.element] ?? {fill: T.muted, text: T.paper};
        const text = atom.label || atom.element;
        const lit = isSpotted(spot?.target, `atom:${index}`) || spot?.target === `element:${atom.element}`;
        return (
          <g key={`a-${index}`} opacity={spot?.target.startsWith("order:") ? 1 : spotOpacity(spot, lit)} data-atom={index}>
            {spot && lit && <circle data-focus={atom.element} cx={atom.x} cy={atom.y}
              r={R + 5 + 4 * spot.level} fill="none" stroke={T.accent} strokeWidth={3} opacity={spot.level} />}
            <circle cx={atom.x} cy={atom.y} r={R} fill={style.fill} stroke={T.ink} strokeWidth={2} />
            <text x={atom.x} y={atom.y + 7} textAnchor="middle"
              style={{font: `700 ${text.length > 2 ? 19 : text.length > 1 ? 22 : 24}px ${T.sans}`, fill: style.text}}>
              {text}
            </text>
            {atom.charge ? (
              <text x={atom.x + R * 0.75} y={atom.y - R * 0.65} textAnchor="middle"
                style={{font: `700 18px ${T.sans}`, fill: T.ink}}>{atom.charge}</text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
};

export type PedigreeIndividual = {
  id: string;
  sex: "male" | "female";
  generation: number;
  order: number;
  affected?: boolean;
  carrier?: boolean;
  deceased?: boolean;
  label?: string;
};
export type PedigreeUnion = {parents: [string, string]; children: string[]};

const PED_COL = 160;
const PED_ROW = 170;
const PED_PAD = 54;
const PED_SYMBOL = 38;

export const Pedigree: React.FC<{
  x: number; y: number; w: number; h: number;
  individuals: PedigreeIndividual[];
  unions?: PedigreeUnion[];
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, individuals, unions = [], delay = 0, dur = 20}) => {
  const p = useProgress(delay, dur);
  const byId = new Map(individuals.map((person) => [person.id, person]));
  const maxOrder = Math.max(...individuals.map((person) => person.order), 0);
  const maxGen = Math.max(...individuals.map((person) => person.generation), 1);
  const width = PED_PAD * 2 + (maxOrder + 1) * PED_COL;
  const height = PED_PAD * 2 + (maxGen - 1) * PED_ROW + 100;
  const posRaw = (person: PedigreeIndividual) => ({
    x: PED_PAD + person.order * PED_COL + PED_COL / 2,
    y: PED_PAD + (person.generation - 1) * PED_ROW + 36,
  });
  // 独生子女按课本画法挂在父母中点下：只按 order 排会把它对齐到父亲的列，
  // 看起来像"父亲的孩子"而不是"这对夫妇的孩子"。
  const centeredX = new Map<string, number>();
  for (const union of unions) {
    if (union.children.length !== 1) continue;
    const father = byId.get(union.parents[0]);
    const mother = byId.get(union.parents[1]);
    if (!father || !mother) continue;
    centeredX.set(union.children[0], (posRaw(father).x + posRaw(mother).x) / 2);
  }
  const pos = (person: PedigreeIndividual) => {
    const base = posRaw(person);
    const center = centeredX.get(person.id);
    return {x: center === undefined ? base.x : center, y: base.y};
  };
  return (
    <svg width={w} height={h} viewBox={`0 0 ${width} ${height}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      {unions.map((union, index) => {
        const a = byId.get(union.parents[0]);
        const b = byId.get(union.parents[1]);
        if (!a || !b) return null;
        const pa = pos(a);
        const pb = pos(b);
        const left = Math.min(pa.x, pb.x);
        const right = Math.max(pa.x, pb.x);
        const yMid = pa.y;
        const children = union.children.map((id) => byId.get(id)).filter((child): child is PedigreeIndividual => Boolean(child));
        const childXs = children.map((child) => pos(child).x);
        const descentY = yMid + 68;
        return (
          <g key={`u-${index}`}>
            <line x1={left} y1={yMid} x2={right} y2={yMid} stroke={T.ink} strokeWidth={2.6} />
            {children.length ? (
              <>
                <line x1={(left + right) / 2} y1={yMid} x2={(left + right) / 2} y2={descentY} stroke={T.ink} strokeWidth={2.6} />
                {/* 横向支线必须含中点：只有一个孩子时 min/max 都是孩子的 x，
                    支线长度为 0，孩子就与父母断开了（实测确实断开）。 */}
                <line x1={Math.min((left + right) / 2, ...childXs)} y1={descentY}
                  x2={Math.max((left + right) / 2, ...childXs)} y2={descentY}
                  stroke={T.ink} strokeWidth={2.6} />
                {children.map((child) => {
                  const pc = pos(child);
                  return <line key={`c-${index}-${child.id}`} x1={pc.x} y1={descentY} x2={pc.x} y2={pc.y - PED_SYMBOL / 2}
                    stroke={T.ink} strokeWidth={2.6} />;
                })}
              </>
            ) : null}
          </g>
        );
      })}
      {individuals.map((person) => {
        const {x: px, y: py} = pos(person);
        const common = {fill: person.affected ? T.accent : T.paper, stroke: T.ink, strokeWidth: 2.6} as const;
        return (
          <g key={person.id}>
            {person.sex === "male" ? (
              <rect x={px - PED_SYMBOL / 2} y={py - PED_SYMBOL / 2} width={PED_SYMBOL} height={PED_SYMBOL} {...common} />
            ) : (
              <circle cx={px} cy={py} r={PED_SYMBOL / 2} {...common} />
            )}
            {person.carrier ? <circle cx={px} cy={py} r={5} fill={T.ink} /> : null}
            {person.deceased ? (
              <line x1={px - PED_SYMBOL / 2 - 7} y1={py + PED_SYMBOL / 2 + 7}
                x2={px + PED_SYMBOL / 2 + 7} y2={py - PED_SYMBOL / 2 - 7} stroke={T.ink} strokeWidth={2.6} />
            ) : null}
            <text x={px} y={py + PED_SYMBOL / 2 + 24} textAnchor="middle"
              style={{font: `500 18px ${T.mono}`, fill: T.muted}}>{person.label || person.id}</text>
          </g>
        );
      })}
    </svg>
  );
};

/* ─────────────────────── 表格 / 韦恩图 / 统计图 / 平面几何（2026-11-24） ──
 * 视频线补齐数学/统计最常用的四类静态图元。模型只报数据与结构，表格宽度、
 * 圆的位置、坐标轴、几何比例都由组件决定；坐标系 y 轴向上，和数学课本一致。
 */
export const Table: React.FC<{
  x: number; y: number; w: number;
  headers: string[];
  rows: string[][];
  highlightCol?: number;
  drawWindow?: unknown;
  delay?: number;
  dur?: number;
}> = ({x, y, w, headers, rows, highlightCol, drawWindow, delay = 0, dur = 18}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  const times = drawTimes(drawWindow, Math.max(rows.length, 1));
  let activeRow = -1;
  if (times && times.length) {
    for (let i = 0; i < times.length; i++) if (frame >= times[i]) activeRow = i;
    if (frame < times[0]) activeRow = -1;
  }
  return (
    <div style={{position: "absolute", left: x, top: y, width: w, opacity: p, fontFamily: T.sans}}>
      <table style={{width: "100%", borderCollapse: "separate", borderSpacing: 0, fontSize: 27, color: T.ink,
        background: "#fff", borderRadius: 12, overflow: "hidden", boxShadow: "0 8px 22px rgba(28,24,22,0.05)"}}>
        {headers.length ? (
          <thead>
            <tr>
              {headers.map((header, index) => (
                <th key={index} style={{padding: "16px 20px", textAlign: "left", fontWeight: 600,
                  background: "rgba(176,80,30,0.08)", borderBottom: `2px solid ${T.rule}`,
                  color: T.ink, letterSpacing: "0.02em"}}>{header}</th>
              ))}
            </tr>
          </thead>
        ) : null}
        <tbody>
          {rows.map((row, rowIndex) => {
            const k = times ? appearAt(frame, times[rowIndex]) : 1;
            if (k <= 0) return null;
            const hot = activeRow === rowIndex && times !== null;
            return (
              <tr key={rowIndex} style={{opacity: k, transform: `translateY(${(1 - k) * 8}px)`}}>
                {row.map((cell, cellIndex) => {
                  const colHot = highlightCol === cellIndex;
                  return (
                    <td key={cellIndex} style={{
                      padding: "15px 20px", borderBottom: rowIndex === rows.length - 1 ? "none" : `1px solid ${T.rule}`,
                      background: hot ? "rgba(176,80,30,0.085)" : colHot ? "rgba(47,93,138,0.07)"
                        : rowIndex % 2 ? "rgba(245,242,234,0.55)" : "#fff",
                      fontWeight: hot || colHot ? 600 : 400, color: hot ? T.ink : T.soft,
                      borderLeft: hot && cellIndex === 0 ? `4px solid ${T.accent}` : "4px solid transparent",
                    }}>{cell}</td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};

export type VennRegionKey = "a" | "b" | "c" | "ab" | "ac" | "bc" | "abc";

export const Venn: React.FC<{
  x: number; y: number; w: number; h: number;
  circles: string[];
  regions: Partial<Record<VennRegionKey, string>>;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, circles, regions, delay = 0, dur = 18}) => {
  const p = useProgress(delay, dur);
  const n = Math.min(circles.length, 3);
  const W = 640, H = 300, R = 92;
  const centers = n <= 2
    ? [{x: W / 2 - R / 1.6, y: H / 2}, {x: W / 2 + R / 1.6, y: H / 2}]
    : [{x: W / 2, y: H / 2 - R / 1.4}, {x: W / 2 - R / 1.5, y: H / 2 + R / 2.6}, {x: W / 2 + R / 1.5, y: H / 2 + R / 2.6}];
  const colors = ["rgba(176,80,30,0.12)", "rgba(47,93,138,0.12)", "rgba(61,107,79,0.12)"];
  const regionPos = (key: VennRegionKey): {x: number; y: number} | null => {
    const cx = W / 2, cy = H / 2, off = R / 2.2;
    if (n === 2) {
      if (key === "a") return {x: cx - off - R / 2.2, y: cy + 6};
      if (key === "b") return {x: cx + off + R / 2.2, y: cy + 6};
      if (key === "ab") return {x: cx, y: cy + 6};
      return null;
    }
    const [top, left, right] = centers;
    if (key === "a") return {x: top.x, y: top.y + R / 2.6};
    if (key === "b") return {x: left.x - R / 2.4, y: left.y + R / 2.2};
    if (key === "c") return {x: right.x + R / 2.4, y: right.y + R / 2.2};
    if (key === "ab") return {x: (top.x + left.x) / 2 + 6, y: (top.y + left.y) / 2 + 22};
    if (key === "ac") return {x: (top.x + right.x) / 2 - 6, y: (top.y + right.y) / 2 + 22};
    if (key === "bc") return {x: (left.x + right.x) / 2, y: left.y + R / 2.8};
    if (key === "abc") return {x: W / 2, y: H / 2 + 4};
    return null;
  };
  return (
    <svg width={w} height={h} viewBox={`0 0 ${W} ${H}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      {centers.slice(0, n).map((center, index) => (
        <circle key={index} cx={center.x} cy={center.y} r={R}
          fill={colors[index]} stroke={[T.accent, T.blue, T.green][index]} strokeWidth={2.4} />
      ))}
      {circles.slice(0, n).map((label, index) => {
        const center = centers[index];
        const dx = n === 2 ? (index === 0 ? -R - 12 : R + 12) : index === 0 ? 0 : index === 1 ? -R - 12 : R + 12;
        const dy = n === 2 ? 8 : index === 0 ? -R - 12 : R + 28;
        return <text key={`c-${index}`} x={center.x + dx} y={center.y + dy}
          textAnchor={n === 2 ? (index === 0 ? "end" : "start") : index === 0 ? "middle" : index === 1 ? "end" : "start"}
          style={{font: `600 24px ${T.sans}`, fill: T.ink}}>{label}</text>;
      })}
      {(Object.entries(regions) as Array<[VennRegionKey, string]>).map(([key, text]) => {
        if (!text) return null;
        const pos = regionPos(key);
        return pos ? <text key={key} x={pos.x} y={pos.y} textAnchor="middle"
          style={{font: `500 22px ${T.sans}`, fill: T.soft}}>{text}</text> : null;
      })}
    </svg>
  );
};

export type ChartSeries = {label: string; values: number[]; color?: string};

export const Chart: React.FC<{
  x: number; y: number; w: number; h: number;
  type?: "bar" | "line";
  labels: string[];
  series: ChartSeries[];
  drawWindow?: unknown;
  yLabel?: string;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, type = "bar", labels, series, yLabel, drawWindow, delay = 0, dur = 22}) => {
  const frame = useCurrentFrame();
  const times = drawTimes(drawWindow, labels.length);
  const visible = times ? times.filter(t => t <= frame).length : labels.length;
  const active = times && visible > 0 && frame - times[visible-1] < 80 ? visible - 1 : -1;
  const p = useProgress(delay, dur);
  if (!series.length || !labels.length) return null;
  const W = h >= 500 ? 1210 : 900, H = 520;
  const left = yLabel ? 116 : 78, right = series.length > 1 ? 210 : 36, top = 70, bottom = 94;
  const plotW = W - left - right, plotH = H - top - bottom;
  const all = series.flatMap((item) => item.values);
  const hi = Math.max(...all, 0), lo = Math.min(...all, 0);
  const rough = (hi-lo || 1) / 5;
  const order = 10 ** Math.floor(Math.log10(rough));
  const step = ([1, 2, 2.5, 5, 10].find(v => v * order >= rough) ?? 10) * order;
  const min = Math.floor(lo / step) * step;
  const count = Math.max(1,Math.ceil(hi / step) - Math.floor(lo / step));
  const span = step * count;
  const yOf = (value: number) => top + plotH - ((value - min) / span) * plotH;
  const colors = [T.accent, T.blue, T.green, T.muted];
  const groupW = plotW / labels.length;
  const barW = Math.min(64, (groupW * 0.7) / series.length);
  return (
    <svg width={w} height={h} viewBox={`0 0 ${W} ${H}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      {Array.from({length:count+1}, (_,ratio) => {
        const value = Number((min + step * ratio).toPrecision(10));
        const yy = yOf(value);
        return (
          <g key={ratio}>
            <line x1={left} y1={yy} x2={W - right} y2={yy} stroke={T.rule} strokeWidth={1.4} />
            <text x={left - 14} y={yy + 7} textAnchor="end"
              style={{font: `500 23px ${T.mono}`, fill: T.muted}}>{value}</text>
          </g>
        );
      })}
      <line x1={left} y1={top} x2={left} y2={H - bottom} stroke={T.ink} strokeWidth={2} />
      <line x1={left} y1={H - bottom} x2={W - right} y2={H - bottom} stroke={T.ink} strokeWidth={2} />
      {min < 0 && <line x1={left} y1={yOf(0)} x2={W-right} y2={yOf(0)} stroke={T.ink} strokeWidth={2}/>}
      {labels.map((label, index) => (
        <text key={label} x={left + groupW * (index + 0.5)} y={H - bottom + 60} textAnchor="middle"
          style={{font: `600 27px ${T.sans}`, fill: index===active ? T.accent : T.soft}}>{label}</text>
      ))}
      {series.map((item, seriesIndex) => {
        const color = item.color || colors[seriesIndex % colors.length];
        if (type === "line") {
          const points = item.values.slice(0, visible).map((value, index) => `${left + groupW * (index + 0.5)},${yOf(value)}`).join(" ");
          return (
            <g key={item.label}>
              <polyline points={points} fill="none" stroke={color} strokeWidth={3.4} strokeLinejoin="round" />
              {item.values.slice(0, visible).map((value, index) => (
                <circle data-value={value} key={index} cx={left + groupW * (index + 0.5)} cy={yOf(value)} r={active===index?9:5} fill={color} />
              ))}
            </g>
          );
        }
        return (
          <g key={item.label}>
            {item.values.slice(0, visible).map((value, index) => {
              const cx = left + groupW * (index + 0.5) + (seriesIndex - (series.length - 1) / 2) * barW;
              const zero = yOf(0);
              const tip = yOf(value * appearAt(frame, times?.[index]));
              return <rect key={index} data-value={value} x={cx - barW * 0.42} y={Math.min(tip,zero)} width={barW * 0.84}
                height={Math.abs(zero-tip)} fill={color} opacity={active<0 || active===index ? 1 : 0.62} />;
            })}
          </g>
        );
      })}
      {series.map((item, index) => (
        <g key={`legend-${item.label}`}>
          <rect x={W - 204} y={series.length===1 ? 5 : top + index * 30} width={16} height={16}
            fill={item.color || colors[index % colors.length]} />
          <text x={W - 180} y={series.length===1 ? 20 : top + index * 30 + 14}
            style={{font: `500 19px ${T.sans}`, fill: T.soft}}>{item.label}</text>
        </g>
      ))}
      {series.length===1 && labels.length<=6 && series[0].values.slice(0,visible).map((v,i)=>
        <text key={i} x={left+groupW*(i+0.5)} y={yOf(v)+(v<0?28:-15)} textAnchor="middle"
          style={{font: `600 25px ${T.mono}`, fill:T.ink, paintOrder:"stroke",stroke:T.paper,strokeWidth:5}}
          opacity={appearAt(frame,times?.[i])}>{v}</text>)}
      {active >= 0 && series.length === 1 && <text x={left} y={22}
        style={{font: `600 23px ${T.sans}`, fill:T.accent}}>{labels[active]} · {series[0].values[active]}</text>}
      {yLabel ? <text x={22} y={top + plotH / 2} transform={`rotate(-90 22 ${top + plotH / 2})`}
        textAnchor="middle" style={{font: `500 20px ${T.sans}`, fill: T.muted}}>{yLabel}</text> : null}
    </svg>
  );
};

export type GeoPoint = {id: string; x: number; y: number; label?: string};
export type GeoSegment = {from: string; to: string; style?: "solid" | "dashed" | "aux"; label?: string};
export type GeoCircleData = {center: string; r?: number; through?: string; style?: "solid" | "dashed" | "aux"};
export type GeoAngleData = {vertex: string; from: string; to: string; deg?: number; right?: boolean; label?: string};

export const Geometry: React.FC<{
  x: number; y: number; w: number; h: number;
  points: GeoPoint[];
  segments?: GeoSegment[];
  spokenStarts?: Record<string, number>;
  circles?: GeoCircleData[];
  angles?: GeoAngleData[];
  /** Python 按节拍给的 `[from, to]`：这块图内部按"轮廓→标点→连线→标角"逐项出现。 */
  drawWindow?: unknown;
  /** `[[from, to, "point:A"], ...]`：这一帧指着哪个点/边/圆/角。 */
  spotSpans?: unknown;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, points, spokenStarts, segments = [], circles = [], angles = [], drawWindow, spotSpans, delay = 0, dur = 22}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  if (points.length < 2) return null;
  const byId = new Map(points.map((point) => [point.id, point]));
  const W = 760, H = 520, PAD = 56;
  const xs = points.map((point) => point.x);
  const ys = points.map((point) => point.y);
  const avgX = xs.reduce((sum, value) => sum + value, 0) / points.length;
  const avgY = ys.reduce((sum, value) => sum + value, 0) / points.length;
  // 定标框要连圆一起算：椭圆题里 F1/F2/O 都落在椭圆内部，只按这些点算比例，
  // 半径 240 的轮廓会直接画到标题上（实测确实会）。
  const ringXs: number[] = [];
  const ringYs: number[] = [];
  for (const circle of circles) {
    const center = byId.get(circle.center);
    if (!center) continue;
    const edge = circle.through ? byId.get(circle.through) : undefined;
    const radius = circle.r ?? (edge ? Math.hypot(edge.x - center.x, edge.y - center.y) : 0);
    if (!(radius > 0)) continue;
    ringXs.push(center.x - radius, center.x + radius);
    ringYs.push(center.y - radius, center.y + radius);
  }
  const spanXs = [...xs, ...ringXs];
  const spanYs = [...ys, ...ringYs];
  const bw = Math.max(Math.max(...spanXs) - Math.min(...spanXs), 1);
  const bh = Math.max(Math.max(...spanYs) - Math.min(...spanYs), 1);
  const scale = Math.min((W - PAD * 2) / bw, (H - PAD * 2) / bh);
  const cx = (Math.min(...spanXs) + Math.max(...spanXs)) / 2;
  const cy = (Math.min(...spanYs) + Math.max(...spanYs)) / 2;
  const sx = (value: number) => W / 2 + (value - cx) * scale;
  const sy = (value: number) => H / 2 - (value - cy) * scale;
  const stroke = (style?: GeoSegment["style"]) =>
    style === "dashed" ? {strokeDasharray: "10 8", opacity: 0.75} : style === "aux" ? {strokeDasharray: "6 7", opacity: 0.85} : {};
  const point = (id?: string) => (id ? byId.get(id) : undefined);
  // 画图顺序就是讲题顺序：先有轮廓和点，再连线，最后标角。下标按这个顺序排。
  const nCircles = circles.length, nPoints = points.length, nSegments = segments.length;
  const times = drawTimes(drawWindow, nCircles + nPoints + nSegments + angles.length);
  // 这一帧指着谁：被指的图元换强调色加粗，其余压暗——"指着 F₁"和"整块打光"的区别。
  const spot = spotAt(spotSpans, frame);
  const pair = spot?.target.startsWith("pair:") ? spot.target.slice(5).split("|") : [];
  const litOf = (selector: string) => pair.includes(selector) || isSpotted(spot?.target, selector);
  const fadeOf = (selector: string, at: number | undefined) =>
    appearAt(frame, at) * spotOpacity(spot, litOf(selector));
  // 白板式描边：实线按节拍一笔画出来，而不是整条淡入。辅助线移动端点，保留虚线。
  const drawP = (at: number | undefined) => {
    if (at === undefined || !drawWindow) return 1;
    return interpolate(frame, [at, at + 14], [0, 1],
      {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
  };
  const isPlainStroke = (style?: string) => !style || style === "solid";
  const toneOf = (selector: string, base: string) =>
    spot && spot.target === selector ? T.accent : base;
  const widthOf = (selector: string, base: number) =>
    spot && spot.target === selector ? base + 1.4 : base;
  return (
    <svg width={w} height={h} viewBox={`0 0 ${W} ${H}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      {circles.map((circle, index) => {
        const center = point(circle.center);
        if (!center) return null;
        const edge = circle.through ? point(circle.through) : undefined;
        const radius = circle.r ?? (edge ? Math.hypot(edge.x - center.x, edge.y - center.y) : 1);
        const selector = `circle:${circle.center}`;
        const drawing = Boolean(drawWindow) && isPlainStroke(circle.style);
        const progress = drawP(times?.[index]);
        const appear = drawing ? (progress > 0 ? 1 : 0) : appearAt(frame, times?.[index]);
        // 用 <g> 承担淡入：stroke(style) 自己带 opacity（aux 0.45），会盖掉行内 opacity。
        return (
          <g key={`c-${index}`} opacity={appear * spotOpacity(spot, litOf(selector))}>
            <circle cx={sx(center.x)} cy={sy(center.y)} r={radius * scale}
              fill="none" stroke={toneOf(selector, T.ink)} strokeWidth={widthOf(selector, 2.6)}
              {...(drawing ? {pathLength: 1, strokeDasharray: 1, strokeDashoffset: 1 - progress} : stroke(circle.style))} />
          </g>
        );
      })}
      {segments.map((segment, index) => {
        const a = point(segment.from);
        const b = point(segment.to);
        if (!a || !b) return null;
        const selector = `segment:${segment.from}-${segment.to}`;
        const ax = sx(a.x), ay = sy(a.y), bx = sx(b.x), by = sy(b.y);
        const dx = bx - ax, dy = by - ay;
        const len = Math.hypot(dx, dy) || 1;
        const mx = (ax + bx) / 2;
        const my = (ay + by) / 2;
        // 标签落在边的法线方向，避免布局检查把"线穿字"当成重叠。
        const lx = mx + (-dy / len) * 20;
        const ly = my + (dx / len) * 20 + 7;
        const at = spokenStarts?.[selector] ?? times?.[nCircles + nPoints + index];
        const aux = segment.style === "aux";
        const start = at ?? Math.min(60, segments.slice(0,index).filter(s => s.style === "aux").length * 15);
        const penFrames=Math.max(10,Math.min(26,Math.ceil(len/24)));
        const pen = aux ? Math.max(0, Math.min(1, (frame-start)/penFrames)) : 1;
        const drawing = Boolean(drawWindow) && isPlainStroke(segment.style);
        const progress = drawP(at);
        return (
          <g key={`s-${index}`} data-segment={selector} opacity={pen === 0 ? 0 : fadeOf(selector, at)}>
            <line x1={ax} y1={ay} x2={ax+(bx-ax)*pen} y2={ay+(by-ay)*pen}
              stroke={pair.includes(selector) ? (pair[0] === selector ? "#0369a1" : "#b45309") : toneOf(selector, aux ? "#08796e" : T.ink)}
              strokeWidth={pair.includes(selector) ? 5 : widthOf(selector, 2.6)}
              strokeLinecap="round"
              {...(drawing
                ? {pathLength: 1, strokeDasharray: 1, strokeDashoffset: 1 - progress}
                : stroke(segment.style))} />
            {aux && pen > 0 && pen < 1 && <circle cx={ax+(bx-ax)*pen} cy={ay+(by-ay)*pen} r={4} fill="#08796e"/>}
            {aux&&pen===1&&frame<start+penFrames+36&&[a,b].map((pt,j)=>
              <circle key={j} data-proof-end={selector} cx={sx(pt.x)} cy={sy(pt.y)} r={11}
                fill="none" stroke="#08796e" strokeWidth={2.5} opacity={Math.min(1,(start+penFrames+36-frame)/12)}/>)}
            {segment.label && pen === 1 ? (
              <text x={lx} y={ly} textAnchor="middle"
                style={{font: `500 19px ${T.sans}`, fill: toneOf(selector, T.muted), paintOrder: "stroke", stroke: T.paper, strokeWidth: 5}}>
                {segment.label}
              </text>
            ) : null}
          </g>
        );
      })}
      {angles.map((angle, index) => {
        const vertex = point(angle.vertex);
        const from = point(angle.from);
        const to = point(angle.to);
        if (!vertex || !from || !to) return null;
        const vx = sx(vertex.x), vy = sy(vertex.y);
        const ax = sx(from.x), ay = sy(from.y);
        const bx = sx(to.x), by = sy(to.y);
        const ux = (ax - vx) / (Math.hypot(ax - vx, ay - vy) || 1);
        const uy = (ay - vy) / (Math.hypot(ax - vx, ay - vy) || 1);
        const wx = (bx - vx) / (Math.hypot(bx - vx, by - vy) || 1);
        const wy = (by - vy) / (Math.hypot(bx - vx, by - vy) || 1);
        const selector = `angle:${angle.vertex}`;
        const fade = {opacity: fadeOf(selector, times?.[nCircles + nPoints + nSegments + index])};
        if (angle.right) {
          const size = 20;
          const d = `M ${vx + ux * size} ${vy + uy * size} L ${vx + (ux + wx) * size} ${vy + (uy + wy) * size} L ${vx + wx * size} ${vy + wy * size}`;
          return <path key={`a-${index}`} d={d} fill="none" stroke={T.accent} strokeWidth={2.4} {...fade} />;
        }
        const start = Math.atan2(uy, ux);
        const end = Math.atan2(wy, wx);
        let delta = end - start;
        while (delta <= -Math.PI) delta += Math.PI * 2;
        while (delta > Math.PI) delta -= Math.PI * 2;
        const radius = 36;
        const large = Math.abs(delta) > Math.PI ? 1 : 0;
        const sweep = delta > 0 ? 1 : 0;
        const d = `M ${vx + Math.cos(start) * radius} ${vy + Math.sin(start) * radius} A ${radius} ${radius} 0 ${large} ${sweep} ${vx + Math.cos(end) * radius} ${vy + Math.sin(end) * radius}`;
        return (
          <g key={`a-${index}`} {...fade}>
            <path d={d} fill="none" stroke={T.accent} strokeWidth={2.4} />
            {angle.deg !== undefined || angle.label ? (
              <text x={vx + Math.cos((start + end) / 2) * (radius + 26)}
                y={vy + Math.sin((start + end) / 2) * (radius + 26) + 7}
                textAnchor="middle" style={{font: `500 20px ${T.sans}`, fill: T.accent}}>
                {angle.label || `${angle.deg}°`}
              </text>
            ) : null}
          </g>
        );
      })}
      {points.map((point, index) => {
        const px = sx(point.x), py = sy(point.y);
        const dx = px >= sx(avgX) ? 1 : -1;
        const dy = py >= sy(avgY) ? 1 : -1;
        const selector = `point:${point.id}`;
        return (
          <g key={point.id} opacity={fadeOf(selector, times?.[nCircles + index])}>
            <circle cx={px} cy={py} r={spot && spot.target === selector ? 6.4 : 4.4}
              fill={toneOf(selector, T.ink)} />
            <text x={px + dx * 14} y={py + dy * 14 + 6} textAnchor={dx > 0 ? "start" : "end"}
              style={{font: `600 23px ${T.sans}`, fill: toneOf(selector, T.ink), paintOrder: "stroke", stroke: T.paper, strokeWidth: 3}}>
              {point.label || point.id}
            </text>
          </g>
        );
      })}
    </svg>
  );
};

/* ─────────────────────── 立体几何 / 分子空间结构（2026-11-24） ──────────
 * 零依赖正交投影：点在世界坐标（z 向上），视角 yaw/pitch 由 spec 给；
 * 面按平均深度排序后填充，棱按 spec 的 solid/dashed 画。视频里不拖拽，
 * 但可以由旁白分幕切换 view，达到"每一步一个观察角"。
 */
export type SolidPoint = {id: string; at: [number, number, number]; label?: string};
export type SolidEdge = {from: string; to: string; style?: "solid" | "dashed"; label?: string};
export type SolidFace = {ids: string[]; opacity?: number};
export type SolidTarget = {from: string; to: string; label?: string};
export type SolidCrossSection = {plane: [string, string, string]; label?: string};
export type SolidAxes = {origin: string; length: number; labels?: string[]; ticks?: number};

/** Intersect the plane through three point ids with the wireframe edges and
 *  order the hit points around their centroid (same contract as the scene3d
 *  preview's computeCrossSection). */
function solidCrossSection(
  points: SolidPoint[],
  edges: SolidEdge[],
  plane: SolidCrossSection["plane"],
): Array<[number, number, number]> {
  if (!Array.isArray(plane) || plane.length !== 3) return [];
  const ids = plane.map(String);
  if (new Set(ids).size !== 3) return [];
  const lookup = new Map(points.map((p) => [p.id, p.at]));
  const p0 = lookup.get(ids[0]), p1 = lookup.get(ids[1]), p2 = lookup.get(ids[2]);
  if (!p0 || !p1 || !p2) return [];
  const sub = (a: number[], b: number[]): [number, number, number] => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const dot = (a: number[], b: number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a: number[], b: number[]): [number, number, number] => [
    a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0],
  ];
  const normal = cross(sub(p1, p0), sub(p2, p0));
  const nLen = Math.hypot(normal[0], normal[1], normal[2]);
  if (nLen <= 1e-9) return [];
  const n = normal.map((v) => v / nLen) as [number, number, number];
  let scale = 1;
  for (const edge of edges) {
    const a = lookup.get(edge.from), b = lookup.get(edge.to);
    if (a && b) scale = Math.max(scale, Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]));
  }
  const eps = Math.max(1e-7, scale * 1e-5);
  const hits: Array<[number, number, number]> = [];
  for (const edge of edges) {
    const a = lookup.get(edge.from), b = lookup.get(edge.to);
    if (!a || !b) continue;
    const da = dot(sub(a, p0), n), db = dot(sub(b, p0), n);
    if (Math.abs(da) <= eps && Math.abs(db) <= eps) continue;
    if (Math.abs(da - db) < eps) continue;
    const t = da / (da - db);
    if (t < -1e-6 || t > 1 + 1e-6) continue;
    const point: [number, number, number] = [
      a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t,
    ];
    if (!hits.some((h) => Math.hypot(h[0] - point[0], h[1] - point[1], h[2] - point[2]) <= eps)) {
      hits.push(point);
    }
  }
  if (hits.length < 3) return [];
  const centroid = hits.reduce(
    (sum, p) => [sum[0] + p[0] / hits.length, sum[1] + p[1] / hits.length, sum[2] + p[2] / hits.length],
    [0, 0, 0],
  );
  const uRaw = sub(p1, p0);
  const uLen = Math.hypot(uRaw[0], uRaw[1], uRaw[2]) || 1;
  const u = uRaw.map((v) => v / uLen) as [number, number, number];
  const v = cross(n, u);
  return hits.sort((a, b) => {
    const da = sub(a, centroid), db = sub(b, centroid);
    return Math.atan2(dot(da, v), dot(da, u)) - Math.atan2(dot(db, v), dot(db, u));
  });
}

export const Solid: React.FC<{
  x: number; y: number; w: number; h: number;
  points: SolidPoint[];
  edges: SolidEdge[];
  faces?: SolidFace[];
  view?: {yaw?: number; pitch?: number; zoom?: number};
  targets?: SolidTarget[];
  crossSection?: SolidCrossSection;
  axes?: SolidAxes;
  /** Convex solid with complete faces: derive hidden edges from the view. */
  autoHidden?: boolean;
  delay?: number;
  dur?: number;
  spotSpans?: unknown;
  drawWindow?: unknown;
}> = ({x, y, w, h, points, edges, faces = [], view, targets = [], crossSection, axes, autoHidden = false, delay = 0, dur = 20, spotSpans, drawWindow}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  const spot = spotAt(spotSpans, frame);
  if (points.length < 2) return null;
  const yaw = ((view?.yaw ?? -32) * Math.PI) / 180;
  const pitch = ((view?.pitch ?? 18) * Math.PI) / 180;
  const zoom = view?.zoom ?? 1;
  const W = 900, H = 600, PAD = 72;
  const projected = points.map((point) => {
    const [px, py, pz] = point.at;
    const x1 = px * Math.cos(yaw) - py * Math.sin(yaw);
    const y1 = px * Math.sin(yaw) + py * Math.cos(yaw);
    const y2 = y1 * Math.cos(pitch) - pz * Math.sin(pitch);
    const depth = y1 * Math.sin(pitch) + pz * Math.cos(pitch);
    return {id: point.id, label: point.label || point.id, sx: x1, sy: -y2, depth};
  });
  const lookup = new Map(projected.map((point) => [point.id, point]));
  const xs = projected.map((point) => point.sx);
  const ys = projected.map((point) => point.sy);
  const bw = Math.max(Math.max(...xs) - Math.min(...xs), 1e-6);
  const bh = Math.max(Math.max(...ys) - Math.min(...ys), 1e-6);
  const scale = Math.min((W - PAD * 2) / bw, (H - PAD * 2) / bh) * zoom;
  const cx0 = (Math.min(...xs) + Math.max(...xs)) / 2;
  const cy0 = (Math.min(...ys) + Math.max(...ys)) / 2;
  const sx = (value: number) => W / 2 + (value - cx0) * scale;
  const sy = (value: number) => H / 2 + (value - cy0) * scale;
  const pointOf = (id: string) => lookup.get(id);
  const projectAt = (at: [number, number, number]): [number, number] => {
    const x1 = at[0] * Math.cos(yaw) - at[1] * Math.sin(yaw);
    const y1 = at[0] * Math.sin(yaw) + at[1] * Math.cos(yaw);
    const y2 = y1 * Math.cos(pitch) - at[2] * Math.sin(pitch);
    return [sx(x1), sy(-y2)];
  };
  const sectionPoints = crossSection ? solidCrossSection(points, edges, crossSection.plane) : [];
  const worldLookup = new Map(points.map((p) => [p.id, p.at]));
  // Optional x/y/z coordinate frame from an existing point.
  const axisData: Array<{p0: [number, number]; p1: [number, number]; color: string; label: string; ticks: Array<[number, number]>}> = [];
  if (axes && worldLookup.has(axes.origin) && axes.length > 0) {
    const origin = worldLookup.get(axes.origin) as [number, number, number];
    const dirs: Array<[number, number, number]> = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
    const palette = [T.blue, T.green, T.accent];
    dirs.forEach((dir, index) => {
      const end: [number, number, number] = [
        origin[0] + dir[0] * axes.length,
        origin[1] + dir[1] * axes.length,
        origin[2] + dir[2] * axes.length,
      ];
      const ticks: Array<[number, number]> = [];
      for (let k = 1; k <= Math.min(axes.ticks ?? 0, Math.floor(axes.length)); k += 1) {
        const at: [number, number, number] = [
          origin[0] + dir[0] * k,
          origin[1] + dir[1] * k,
          origin[2] + dir[2] * k,
        ];
        ticks.push(projectAt(at));
      }
      axisData.push({
        p0: projectAt(origin),
        p1: projectAt(end),
        color: palette[index % palette.length],
        label: axes.labels?.[index] || ["x", "y", "z"][index],
        ticks,
      });
    });
  }
  // Convex-solid hidden edges: an edge is hidden when every face it belongs
  // to faces away from the camera. Edges in no face keep their explicit style.
  const autoHiddenMap = new Map<string, boolean>();
  if (autoHidden && faces.length >= 4 && points.length >= 4) {
    const edgeKey = (a: string, b: string) => (a < b ? `${a}\u0000${b}` : `${b}\u0000${a}`);
    const sub3 = (a: number[], b: number[]): [number, number, number] => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
    const dot3 = (a: number[], b: number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    const cross3 = (a: number[], b: number[]): [number, number, number] => [
      a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0],
    ];
    const cam: [number, number, number] = [
      Math.sin(yaw) * Math.sin(pitch), Math.cos(yaw) * Math.sin(pitch), Math.cos(pitch),
    ];
    const centroid = points.reduce(
      (sum, p) => [sum[0] + p.at[0] / points.length, sum[1] + p.at[1] / points.length, sum[2] + p.at[2] / points.length],
      [0, 0, 0],
    );
    const edgeSeen = new Map<string, boolean>();
    for (const face of faces) {
      const ids = face.ids.map(String);
      const pts = ids.map((id) => worldLookup.get(id)).filter((at): at is [number, number, number] => Boolean(at));
      if (pts.length < 3) continue;
      let normal = cross3(sub3(pts[1], pts[0]), sub3(pts[2], pts[0]));
      const faceCenter = pts.reduce(
        (sum, p) => [sum[0] + p[0] / pts.length, sum[1] + p[1] / pts.length, sum[2] + p[2] / pts.length],
        [0, 0, 0],
      );
      if (dot3(normal, sub3(faceCenter, centroid)) < 0) {
        normal = [-normal[0], -normal[1], -normal[2]];
      }
      const front = dot3(normal, cam) > 1e-6;
      for (let i = 0; i < ids.length; i += 1) {
        const key = edgeKey(ids[i], ids[(i + 1) % ids.length]);
        edgeSeen.set(key, (edgeSeen.get(key) ?? false) || front);
      }
    }
    for (const [key, front] of edgeSeen) autoHiddenMap.set(key, front);
  }
  const drawP = (at: number | undefined) => {
    if (at === undefined || !drawWindow) return 1;
    return interpolate(frame, [at, at + 14], [0, 1],
      {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
  };

  const faceOrder = faces
    .map((face, index) => {
      const pts = face.ids.map((id) => pointOf(id)).filter((item): item is NonNullable<typeof item> => Boolean(item));
      const depth = pts.length ? pts.reduce((sum, item) => sum + item.depth, 0) / pts.length : 0;
      return {face, index, pts, depth};
    })
    .sort((a, b) => a.depth - b.depth);
  const edgeTimes = drawTimes(drawWindow, edges.length);
  const pointTimes = drawTimes(drawWindow, points.length);
  const targetTimes = drawTimes(drawWindow, targets.length);

  return (
    <svg width={w} height={h} viewBox={`0 0 ${W} ${H}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      {faceOrder.map(({face, index, pts}) => {
        if (pts.length < 3) return null;
        const selector = `face:${index}`;
        const lit = isSpotted(spot?.target, selector);
        const hot = spot?.target === selector;
        const appear = drawWindow ? appearAt(frame, edgeTimes?.[0]) : 1;
        return (
          <polygon key={`f-${index}`}
            points={pts.map((item) => `${sx(item.sx)},${sy(item.sy)}`).join(" ")}
            fill={hot ? T.blue : T.accent} fillOpacity={(face.opacity ?? 0.12) * (hot ? 1.25 : 1)}
            stroke={hot ? T.accent : T.ink} strokeWidth={hot ? 2.6 : 1.4} strokeLinejoin="round"
            opacity={appear * spotOpacity(spot, lit)} />
        );
      })}
      {axisData.length ? (
        <g opacity={spotOpacity(spot, isSpotted(spot?.target, "axes"))}>
          {axisData.map((axis, index) => {
            const [x0, y0] = axis.p0;
            const [x1, y1] = axis.p1;
            const dx = x1 - x0, dy = y1 - y0;
            const len = Math.hypot(dx, dy) || 1;
            const ux = dx / len, uy = dy / len;
            const tipX = x1, tipY = y1;
            const baseX = x1 - ux * 12, baseY = y1 - uy * 12;
            const px = -uy, py = ux;
            return (
              <g key={`ax-${index}`}>
                <line x1={x0} y1={y0} x2={baseX} y2={baseY}
                  stroke={axis.color} strokeWidth={2.4} strokeLinecap="round" />
                <polygon points={`${tipX},${tipY} ${baseX + px * 5},${baseY + py * 5} ${baseX - px * 5},${baseY - py * 5}`}
                  fill={axis.color} />
                {axis.ticks.map(([tx, ty], tickIndex) => (
                  <circle key={`t-${tickIndex}`} cx={tx} cy={ty} r={3} fill={axis.color} />
                ))}
                <text x={tipX + ux * 16} y={tipY + uy * 16 + 6} textAnchor="middle"
                  style={{font: `600 22px ${T.sans}`, fill: axis.color, paintOrder: "stroke", stroke: T.paper, strokeWidth: 4}}>
                  {axis.label}
                </text>
              </g>
            );
          })}
        </g>
      ) : null}
      {sectionPoints.length >= 3 ? (() => {
        const screen = sectionPoints.map(projectAt);
        const attr = screen.map(([px, py]) => `${px.toFixed(1)},${py.toFixed(1)}`).join(" ");
        const cx = screen.reduce((sum, p) => sum + p[0], 0) / screen.length;
        const cy = screen.reduce((sum, p) => sum + p[1], 0) / screen.length;
        const selector = "crossSection";
        const lit = !spot || spot.target === selector;
        const hot = spot?.target === selector;
        return (
          <g opacity={spotOpacity(spot, lit)}>
            <polygon points={attr} fill={T.accent} fillOpacity={hot ? 0.34 : 0.22}
              stroke={T.accent} strokeWidth={hot ? 3.4 : 2.4} strokeDasharray="10 7" strokeLinejoin="round" />
            <text x={cx} y={cy + 6} textAnchor="middle"
              style={{font: `600 21px ${T.sans}`, fill: T.accent, paintOrder: "stroke", stroke: T.paper, strokeWidth: 5}}>
              {crossSection?.label || "截面"}
            </text>
          </g>
        );
      })() : null}
      {edges.map((edge, index) => {
        const a = pointOf(edge.from);
        const b = pointOf(edge.to);
        if (!a || !b) return null;
        const ax = sx(a.sx), ay = sy(a.sy), bx = sx(b.sx), by = sy(b.sy);
        const dx = bx - ax, dy = by - ay;
        const len = Math.hypot(dx, dy) || 1;
        const lx = (ax + bx) / 2 + (-dy / len) * 18;
        const ly = (ay + by) / 2 + (dx / len) * 18 + 6;
        const selector = `edge:${edge.from}-${edge.to}`;
        const lit = isSpotted(spot?.target, selector);
        const hot = spot?.target === selector;
        const appear = drawWindow ? appearAt(frame, edgeTimes?.[index]) : 1;
        const edgePair = edge.from < edge.to ? `${edge.from}\u0000${edge.to}` : `${edge.to}\u0000${edge.from}`;
        const autoKnown = autoHiddenMap.has(edgePair);
        const dashed = autoHidden && autoKnown ? !autoHiddenMap.get(edgePair) : edge.style === "dashed";
        const drawing = Boolean(drawWindow) && !dashed;
        const progress = drawP(edgeTimes?.[index]);
        return (
          <g key={`e-${index}`} opacity={appear * spotOpacity(spot, lit)}>
            <line x1={ax} y1={ay} x2={bx} y2={by}
              stroke={hot ? T.accent : T.ink} strokeWidth={hot ? 4.6 : dashed ? 2 : 3}
              {...(drawing
                ? {pathLength: 1, strokeDasharray: 1, strokeDashoffset: 1 - progress}
                : {strokeDasharray: dashed ? "10 8" : undefined})}
              opacity={dashed ? 0.55 : 1} strokeLinecap="round" />
            {edge.label ? (
              <text x={lx} y={ly} textAnchor="middle"
                style={{font: `500 19px ${T.sans}`, fill: hot ? T.accent : T.muted, paintOrder: "stroke", stroke: T.paper, strokeWidth: 5}}>
                {edge.label}
              </text>
            ) : null}
          </g>
        );
      })}
      {targets.map((target, index) => {
        const a = pointOf(target.from);
        const b = pointOf(target.to);
        if (!a || !b) return null;
        const ax = sx(a.sx), ay = sy(a.sy), bx = sx(b.sx), by = sy(b.sy);
        const dx = bx - ax, dy = by - ay;
        const len = Math.hypot(dx, dy) || 1;
        const lx = (ax + bx) / 2 + (-dy / len) * 22;
        const ly = (ay + by) / 2 + (dx / len) * 22 + 7;
        const selector = `target:${index}`;
        const lit = !spot || spot.target === selector;
        const hot = spot?.target === selector;
        const appear = drawWindow ? appearAt(frame, targetTimes?.[index]) : 1;
        return (
          <g key={`t-${index}`} opacity={appear * spotOpacity(spot, lit)}>
            <line x1={ax} y1={ay} x2={bx} y2={by}
              stroke={T.accent} strokeWidth={hot ? 5 : 3.6} strokeDasharray="12 8" strokeLinecap="round" />
            {target.label ? (
              <text x={lx} y={ly} textAnchor="middle"
                style={{font: `600 21px ${T.sans}`, fill: T.accent, paintOrder: "stroke", stroke: T.paper, strokeWidth: 5}}>
                {target.label}
              </text>
            ) : null}
          </g>
        );
      })}
      {projected.map((item, index) => {
        const px = sx(item.sx), py = sy(item.sy);
        const dx = px >= W / 2 ? 1 : -1;
        const dy = py >= H / 2 ? 1 : -1;
        const selector = `point:${item.id}`;
        const lit = isSpotted(spot?.target, selector);
        const hot = spot?.target === selector;
        const appear = drawWindow ? appearAt(frame, pointTimes?.[index]) : 1;
        return (
          <g key={item.id} opacity={appear * spotOpacity(spot, lit)}>
            <circle cx={px} cy={py} r={hot ? 7 : 5} fill={hot ? T.accent : T.ink} />
            <text x={px + dx * 14} y={py + dy * 14 + 6} textAnchor={dx > 0 ? "start" : "end"}
              style={{font: `600 22px ${T.sans}`, fill: hot ? T.accent : T.ink, paintOrder: "stroke", stroke: T.paper, strokeWidth: 4}}>
              {item.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
};

export type Scene = {fitCaption?:boolean; prediction?: {at:number; text:string}; voice: string; frames: number; content: React.ReactNode};
type Clip = {text: string; frames: number; src?: string; captions: {at: number; text: string}[]; marks?: SpeechMark[]};
const LEAD = 10; // frames of picture before the voice starts

const clip = (id: string): Clip => {
  const c = (VOICE as Record<string, Clip>)[id];
  if (!c) throw new Error(`scene voice "${id}" has no narration entry in the json block`);
  return c;
};
// A scene lasts as long as planned, or longer when its narration needs the time.
const sceneLength = (s: Scene) => Math.max(s.frames, LEAD + clip(s.voice).frames + 20);

/** Total length of a lesson built from `scenes`; use it for LESSON.durationInFrames. */
export const lessonLength = (scenes: Scene[]) => scenes.reduce((n, s) => n + sceneLength(s), 0);

/**
 * 末拍之后的「想一想」留白。三个点缓慢呼吸，只做一件事：
 * 让学习者知道画面没卡住，是老师故意停下来等他。
 * 不用文字，是因为这类课件中英文都要能播。
 */
const ThinkHint: React.FC<{from: number}> = ({from}) => {
  const f = useCurrentFrame();
  const local = f - from;
  const p = interpolate(local, [0, 12], [0, 1], {extrapolateRight: "clamp"});
  return (
    <div data-lk-caption="true" style={{position: "absolute", left: 120, right: 120, bottom: 116,
      borderTop: `2px solid ${T.rule}`, paddingTop: 22, opacity: p}}>
      <div style={{display: "flex", gap: 12, alignItems: "center"}}>
        {[0, 1, 2].map((i) => (
          <div key={i} style={{
            width: 12, height: 12, borderRadius: 6, background: T.muted,
            opacity: 0.3 + 0.6 * (0.5 + 0.5 * Math.sin((local - i * 7) / 7)),
          }} />
        ))}
      </div>
    </div>
  );
};

/** Plays the scenes back to back, each with its voice-over and captions timed to the voice. */
export const Scenes: React.FC<{scenes: Scene[]}> = ({scenes}) => (
  <Series>
    {scenes.map((s, i) => {
      const c = clip(s.voice);
      const length = sceneLength(s);
      const audioEnd = LEAD + c.frames;
      return (
        <Series.Sequence key={i} durationInFrames={length}>
          {s.content}
          {c.src ? <Sequence from={LEAD} layout="none"><Html5Audio src={c.src} /></Sequence> : null}
          <Sequence durationInFrames={s.prediction ? audioEnd : length} layout="none">
          <Narration fit={s.fitCaption}
            lines={c.captions.map((l) => ({at: LEAD + l.at, text: l.text}))}
            marks={c.marks?.map((m) => ({at: LEAD + m.at, end: LEAD + m.end, text: m.text}))}
          />
          </Sequence>
          {s.prediction ? <Sequence from={audioEnd} layout="none">
            <div data-prediction style={{position:"absolute",left:120,top:811,width:1680,height:110,
              background:"#e3f1ed",borderRadius:18,display:"flex",alignItems:"center",padding:"0 32px",
              fontFamily:T.sans,fontSize:34,color:T.ink,gap:28}}>
              <strong style={{color:"#00786c",whiteSpace:"nowrap"}}>先想一想</strong>{s.prediction.text}
            </div>
          </Sequence> : length - audioEnd > 30 ? <ThinkHint from={audioEnd} /> : null}
        </Series.Sequence>
      );
    })}
  </Series>
);
