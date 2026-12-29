"use client";
/**
 * Scene3DRenderer — native renderer for the "scene3d" visualizer type.
 *
 * Port of the LinKey/k12 Scene3DDiagram (self-developed orthogonal projection
 * + pointer-drag orbit, zero dependencies; see k12 diagram-spec.md §6 for the
 * no-Three.js rationale). Deterministic discipline carries over: projection
 * is a pure function, there is no auto-rotate, dashed edges are declared by
 * the spec, and a spec whose own `checks` fail is not rendered at all —
 * backend validation already rejects those, this is the belt-and-braces half.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Maximize2, RotateCcw, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  applyScene3DParams,
  paramDisplay,
  scene3DParamDefaults,
  scene3DParams,
  scene3DParamsKey,
  type Scene3DParam,
} from "@/lib/scene3d-param";
import { computeCrossSection, computeUnfoldNet, fitNetView } from "@/lib/scene3d-geometry";

/* ───────────────────────── spec types (visualizer contract) ────────────── */

export interface SceneView {
  yaw: number;
  pitch: number;
  zoom: number;
}

interface Scene3DPoint {
  /** Normalized by coerceScene3DSpec: id ?? name, always present. */
  id: string;
  name?: string;
  at: [number, number, number];
  label?: string;
  labelDx?: number;
  labelDy?: number;
}

interface Scene3DEdge {
  from: string;
  to: string;
  style?: "solid" | "dashed";
  label?: string;
}

interface Scene3DFace {
  ids?: string[];
  vertices?: string[];
  opacity?: number;
}

interface Scene3DTarget {
  from: string;
  to: string;
  label?: string;
}

export interface Scene3DCheck {
  kind:
    | "length"
    | "ratio"
    | "angle"
    | "dot"
    | "parallel"
    | "perpendicular"
    | "coplanar"
    | "midpoint"
    | "on_segment";
  edge?: [string, string];
  path?: [string, string];
  of?: [string, string];
  vertex?: string;
  from?: string;
  to?: string;
  a?: [string, string];
  b?: [string, string];
  points?: [string, string, string, string];
  point?: string;
  equals?: number;
  ratio?: number;
  deg?: number;
  tol?: number;
}

export interface Scene3DStep {
  claim: string;
  view: { yaw: number; pitch: number; zoom?: number };
  /** 本步聚焦的点/棱端点名 */
  focus?: string[];
  /** 本步的引导问题（"先想什么"），可选 */
  question?: string;
}

export interface Scene3DSpec {
  kind: "scene3d";
  title?: string;
  /** 引导问题：看图前先想什么（一个 3D 世界 + 一个问题 + 一条观察路径） */
  question?: string;
  /** 步骤即镜头：每一步一个观察角，点击步骤飞到该视角 */
  steps?: Scene3DStep[];
  points: Scene3DPoint[];
  edges: Scene3DEdge[];
  view?: { yaw?: number; pitch?: number; zoom?: number };
  constraints?: string[];
  faces?: Scene3DFace[];
  axes?: { origin: string; length: number; ticks?: number };
  targets?: Scene3DTarget[];
  checks?: Scene3DCheck[];
  caption?: string;
  /** 可选：一个点沿线段移动（拖动一个变量看整张图变化） */
  param?: Scene3DParam;
  /** 可选：1–3 个独立滑杆组成的小控制台（优先于 param） */
  params?: Scene3DParam[];
  /** 可选截面：过三个点 id 的平面与棱框求交，渲染截面多边形 */
  crossSection?: { plane: [string, string, string]; label?: string };
}

/** Defensively normalize a payload that passed backend validation. */
export function coerceScene3DSpec(raw: unknown): Scene3DSpec | null {
  if (!raw || typeof raw !== "object") return null;
  const spec = raw as Partial<Scene3DSpec> & Record<string, unknown>;
  if (spec.kind !== "scene3d" || !Array.isArray(spec.points) || !Array.isArray(spec.edges)) {
    return null;
  }
  const points = spec.points
    .filter(
      (p): p is Scene3DPoint =>
        !!p && typeof p === "object" && Array.isArray((p as Scene3DPoint).at) &&
        (p as Scene3DPoint).at.length === 3 &&
        (p as Scene3DPoint).at.every((v) => Number.isFinite(v)),
    )
    .map((p) => ({
      ...p,
      id: String(p.id ?? p.name ?? ""),
    }))
    .filter((p) => p.id);
  const edges = spec.edges
    .filter(
      (e): e is Scene3DEdge =>
        !!e && typeof e === "object" && typeof (e as Scene3DEdge).from === "string" &&
        typeof (e as Scene3DEdge).to === "string",
    );
  if (points.length < 2) return null;
  return {
    ...(spec as Scene3DSpec),
    points,
    edges,
    faces: Array.isArray(spec.faces) ? spec.faces : [],
    targets: Array.isArray(spec.targets) ? spec.targets : [],
    checks: Array.isArray(spec.checks) ? spec.checks : [],
  };
}

/* ───────────────────────── geometry trust gate (verify.ts port) ─────────── */

const ANGLE_TOL = 1.0;
const relTol = (expected: number, tol?: number) =>
  tol && tol > 0 ? tol : Math.max(0.05, Math.abs(expected) * 0.02);

type V3 = [number, number, number];
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const norm = (v: V3) => Math.hypot(v[0], v[1], v[2]);
const dot3 = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const angleBetween = (a: V3, b: V3) => {
  const na = norm(a);
  const nb = norm(b);
  if (na === 0 || nb === 0) return NaN;
  return (Math.acos(Math.max(-1, Math.min(1, dot3(a, b) / (na * nb)))) * 180) / Math.PI;
};

export interface VerifyReport {
  ok: boolean;
  passed: number;
  failed: number;
}

export function verifyScene3D(spec: Scene3DSpec): VerifyReport {
  const lookup = new Map<string, V3>();
  for (const p of spec.points) lookup.set(p.id, p.at);
  const pt = (id?: string): V3 | null =>
    id !== undefined && lookup.has(id) ? lookup.get(id)! : null;

  let passed = 0;
  let failed = 0;
  for (const check of spec.checks ?? []) {
    try {
      let ok = false;
      const expected = check.equals ?? check.ratio ?? check.deg;
      if (check.kind === "length" && check.edge?.length === 2 && typeof expected === "number") {
        const a = pt(check.edge[0]);
        const b = pt(check.edge[1]);
        ok = !!a && !!b && Math.abs(norm(sub(a, b)) - expected) <= relTol(expected, check.tol);
      } else if (
        check.kind === "ratio" && check.path?.length === 2 && check.of?.length === 2 &&
        typeof expected === "number"
      ) {
        const p1 = pt(check.path[0]);
        const p2 = pt(check.path[1]);
        const q1 = pt(check.of[0]);
        const q2 = pt(check.of[1]);
        if (p1 && p2 && q1 && q2) {
          const den = norm(sub(q2, q1));
          ok = den > 0 && Math.abs(norm(sub(p2, p1)) / den - expected) <= relTol(expected, check.tol);
        }
      } else if (check.kind === "angle" && check.vertex && typeof expected === "number") {
        const v = pt(check.vertex);
        const a = pt(check.from);
        const b = pt(check.to);
        if (v && a && b) {
          const actual = angleBetween(sub(a, v), sub(b, v));
          ok = !Number.isNaN(actual) && Math.abs(actual - expected) <= (check.tol && check.tol > 0 ? check.tol : ANGLE_TOL);
        }
      } else if (check.kind === "dot" && check.a?.length === 2 && check.b?.length === 2 && typeof expected === "number") {
        const a1 = pt(check.a[0]);
        const a2 = pt(check.a[1]);
        const b1 = pt(check.b[0]);
        const b2 = pt(check.b[1]);
        ok = !!a1 && !!a2 && !!b1 && !!b2 &&
          Math.abs(dot3(sub(a2, a1), sub(b2, b1)) - expected) <= relTol(expected, check.tol);
      } else if ((check.kind === "parallel" || check.kind === "perpendicular") && check.a?.length === 2 && check.b?.length === 2) {
        const a1 = pt(check.a[0]);
        const a2 = pt(check.a[1]);
        const b1 = pt(check.b[0]);
        const b2 = pt(check.b[1]);
        if (a1 && a2 && b1 && b2) {
          const actual = angleBetween(sub(a2, a1), sub(b2, b1));
          const tol = check.tol && check.tol > 0 ? check.tol : ANGLE_TOL;
          ok = check.kind === "parallel"
            ? !Number.isNaN(actual) && Math.min(actual, Math.abs(180 - actual)) <= tol
            : !Number.isNaN(actual) && Math.abs(actual - 90) <= tol;
        }
      } else if (check.kind === "coplanar" && check.points?.length === 4) {
        const a = pt(check.points[0]);
        const b = pt(check.points[1]);
        const c = pt(check.points[2]);
        const d = pt(check.points[3]);
        if (a && b && c && d) {
          const u = sub(b, a);
          const v = sub(c, a);
          const w = sub(d, a);
          const n: V3 = [
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
          ];
          const nLen = norm(n);
          if (nLen > 0) {
            const distance = Math.abs(dot3(w, n)) / nLen;
            const span = Math.max(norm(u), norm(v), norm(w), 1);
            const tol = check.tol && check.tol > 0 ? check.tol : 0.02;
            ok = distance <= tol * span;
          }
        }
      } else if ((check.kind === "midpoint" || check.kind === "on_segment") && check.point && check.edge?.length === 2) {
        const m = pt(check.point);
        const a = pt(check.edge[0]);
        const b = pt(check.edge[1]);
        if (m && a && b) {
          const ab = sub(b, a);
          const abLen = norm(ab);
          const ratio = check.kind === "midpoint" ? 0.5 : (check.ratio ?? NaN);
          if (abLen > 0 && ratio >= 0 && ratio <= 1) {
            const target: V3 = [a[0] + ab[0] * ratio, a[1] + ab[1] * ratio, a[2] + ab[2] * ratio];
            const tol = check.tol && check.tol > 0 ? check.tol : Math.max(0.05, abLen * 0.02);
            ok = norm(sub(m, target)) <= tol;
          }
        }
      }
      if (ok) passed += 1;
      else failed += 1;
    } catch {
      failed += 1;
    }
  }
  return { ok: failed === 0, passed, failed };
}

/* ───────────────────────── projection + canvas ─────────────────────────── */

const DEFAULT_VIEW: SceneView = { yaw: -32, pitch: 18, zoom: 1 };
const rad = (deg: number) => (deg * Math.PI) / 180;

/** World → camera plane (pure; z up: yaw around z, then pitch around x). */
export function projectPoint(at: V3, view: SceneView): { x: number; y: number; depth: number } {
  const cy = Math.cos(rad(view.yaw));
  const sy = Math.sin(rad(view.yaw));
  const cp = Math.cos(rad(view.pitch));
  const sp = Math.sin(rad(view.pitch));
  const [x, y, z] = at;
  const x1 = x * cy - y * sy;
  const y1 = x * sy + y * cy;
  const y2 = y1 * cp - z * sp;
  const z2 = y1 * sp + z * cp;
  return { x: x1, y: z2, depth: y2 };
}

// Drafting palette (paper light) — decoupled from the host theme so the
// figure reads the same in chat, fullscreen and screenshots.
const C = {
  ink: "#1a2433",
  muted: "#8a93a5",
  accent: "#0f3fbf",
  halo: "#f7f9fc",
  edge: "#1d5bd8",
  face: "96, 156, 255",
  point: "#ffffff",
  panel: "#f7f9fc",
};
const TARGET_COLOR = "#B7791F";
const AXIS_COLORS = { x: "#e05252", y: "#3fa455", z: "#3b6fe0" };

function SceneCanvas({
  spec,
  view,
  setView,
  logicalW,
  logicalH,
  ariaLabel,
  focus,
  unfolded = false,
  unfoldProgress = 1,
}: {
  spec: Scene3DSpec;
  view: SceneView;
  setView: (v: SceneView) => void;
  logicalW: number;
  logicalH: number;
  ariaLabel: string;
  focus?: string[];
  unfolded?: boolean;
  unfoldProgress?: number;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const dragRef = useRef<{ x: number; y: number } | null>(null);
  const [dragging, setDragging] = useState(false);

  const onPointerDown = useCallback((e: React.PointerEvent<HTMLCanvasElement>) => {
    dragRef.current = { x: e.clientX, y: e.clientY };
    setDragging(true);
    e.currentTarget.setPointerCapture(e.pointerId);
  }, []);

  const onPointerMove = useCallback(
    (e: React.PointerEvent<HTMLCanvasElement>) => {
      const start = dragRef.current;
      if (!start) return;
      const dx = e.clientX - start.x;
      const dy = e.clientY - start.y;
      dragRef.current = { x: e.clientX, y: e.clientY };
      setView({
        yaw: view.yaw + dx * 0.5,
        pitch: Math.max(-85, Math.min(85, view.pitch + dy * 0.5)),
        zoom: view.zoom,
      });
    },
    [setView, view],
  );

  const onPointerUp = useCallback(() => {
    dragRef.current = null;
    setDragging(false);
  }, []);

  const onWheel = useCallback(
    (e: React.WheelEvent<HTMLCanvasElement>) => {
      e.preventDefault();
      const next = Math.max(0.5, Math.min(3, view.zoom * (e.deltaY > 0 ? 0.9 : 1.1)));
      setView({ ...view, zoom: next });
    },
    [setView, view],
  );

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    canvas.width = logicalW * dpr;
    canvas.height = logicalH * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, logicalW, logicalH);

    const points = new Map(spec.points.map((p) => [p.id, p]));
    const focusSet = focus && focus.length ? new Set(focus) : null;
    const projected = spec.points.map((p) => ({ p, pr: projectPoint(p.at, view) }));
    const cx0 = projected.reduce((a, it) => a + it.pr.x, 0) / Math.max(projected.length, 1);
    const cy0 = projected.reduce((a, it) => a + it.pr.y, 0) / Math.max(projected.length, 1);
    // 自动取景（2026-11-24）：按投影包围盒撑满画布，默认就看得清。
    const spanX = Math.max(1e-6, Math.max(...projected.map((it) => it.pr.x)) - Math.min(...projected.map((it) => it.pr.x)));
    const spanY = Math.max(1e-6, Math.max(...projected.map((it) => it.pr.y)) - Math.min(...projected.map((it) => it.pr.y)));
    // 留出固定边距给顶点标签（约 28/24px），避免标签贴边被裁掉。
    const padX = 28;
    const padY = 32;
    const fit = Math.min((logicalW - padX * 2) / spanX, (logicalH - padY * 2) / spanY);
    const S = Math.max(8, Math.min(520, fit)) * view.zoom;
    const toScreen = (pr: { x: number; y: number }) => ({
      x: logicalW / 2 + (pr.x - cx0) * S,
      y: logicalH / 2 - (pr.y - cy0) * S, // canvas y points down → flip
    });

    const haloText = (
      text: string,
      x: number,
      y: number,
      fill: string,
      font: string,
      align: CanvasTextAlign = "left",
    ) => {
      ctx.font = font;
      ctx.textAlign = align;
      ctx.lineJoin = "round";
      ctx.strokeStyle = C.halo;
      ctx.lineWidth = 4;
      ctx.strokeText(text, x, y);
      ctx.fillStyle = fill;
      ctx.fillText(text, x, y);
    };

    if (unfolded) {
      const netFaces = (spec.faces ?? []).map((f) => ({
        ids: Array.isArray(f.ids) ? f.ids : Array.isArray(f.vertices) ? f.vertices : [],
      }));
      const nets = computeUnfoldNet(
        spec.points.map((p) => ({ id: p.id, at: p.at })),
        netFaces,
      );
      const fitNet = nets ? fitNetView(nets, logicalW, logicalH, 56) : null;
      if (nets && fitNet) {
        // 动画：顶点从当前 3D 投影位置插值到摊平后的 2D 位置（smoothstep）。
        const raw = Math.max(0, Math.min(1, unfoldProgress));
        const t = raw * raw * (3 - 2 * raw);
        const screenById = new Map<string, [number, number]>();
        for (const net of nets) {
          const poly: Array<[number, number]> = [];
          net.ids.forEach((id, index) => {
            const p = points.get(id);
            if (!p) return;
            const target = fitNet.toScreen(net.poly[index]);
            const from = toScreen(projectPoint(p.at, view));
            const xy: [number, number] = [
              from.x + (target[0] - from.x) * t,
              from.y + (target[1] - from.y) * t,
            ];
            poly.push(xy);
            if (!screenById.has(id)) screenById.set(id, xy);
          });
          if (poly.length < 3) continue;
          ctx.beginPath();
          ctx.moveTo(poly[0][0], poly[0][1]);
          for (let i = 1; i < poly.length; i += 1) ctx.lineTo(poly[i][0], poly[i][1]);
          ctx.closePath();
          ctx.fillStyle = `rgba(${C.face}, 0.16)`;
          ctx.fill();
          ctx.strokeStyle = C.edge;
          ctx.lineWidth = 2;
          ctx.setLineDash([]);
          ctx.stroke();
        }
        screenById.forEach(([x, y], id) => {
          const p = points.get(id);
          if (!p) return;
          ctx.beginPath();
          ctx.arc(x, y, 4, 0, Math.PI * 2);
          ctx.fillStyle = C.edge;
          ctx.fill();
          ctx.beginPath();
          ctx.arc(x, y, 2, 0, Math.PI * 2);
          ctx.fillStyle = C.point;
          ctx.fill();
          haloText(p.label ?? p.id, x + (p.labelDx ?? 7), y + (p.labelDy ?? -8), C.ink, "600 15px sans-serif");
        });
        ctx.globalAlpha = 1;
        return;
      }
    }

    // ① faces (painter's algorithm: far first) — tolerant of LLM field aliases
    const depthOf = (ids: string[]): number => {
      const ds = ids
        .map((id) => points.get(id))
        .filter(Boolean)
        .map((p) => projectPoint(p!.at, view).depth);
      return ds.length ? ds.reduce((a, b) => a + b, 0) / ds.length : 0;
    };
    const faces = (spec.faces ?? [])
      .map((f) => ({
        ids: Array.isArray(f.ids)
          ? f.ids
          : Array.isArray(f.vertices)
            ? f.vertices
            : Array.isArray(f)
              ? (f as unknown as string[])
              : [],
        opacity: typeof f.opacity === "number" ? f.opacity : 0.16,
      }))
      .filter((f) => f.ids.length >= 3 && f.ids.every((id) => points.has(id)))
      .sort((a, b) => depthOf(a.ids) - depthOf(b.ids));
    for (const face of faces) {
      const poly = face.ids
        .map((id) => {
          const p = points.get(id);
          return p ? toScreen(projectPoint(p.at, view)) : null;
        })
        .filter(Boolean) as Array<{ x: number; y: number }>;
      if (poly.length < 3) continue;
      ctx.beginPath();
      ctx.moveTo(poly[0].x, poly[0].y);
      for (let i = 1; i < poly.length; i++) ctx.lineTo(poly[i].x, poly[i].y);
      ctx.closePath();
      ctx.fillStyle = `rgba(${C.face}, ${
        focusSet
          ? face.ids.some((id) => focusSet.has(id))
            ? face.opacity
            : face.opacity * 0.22
          : face.opacity
      })`;
      ctx.fill();
    }

    // ② axes (GeoGebra convention: x red / y green / z blue)
    if (spec.axes) {
      const o = points.get(spec.axes.origin);
      if (o) {
        const oo = toScreen(projectPoint(o.at, view));
        const L = spec.axes.length;
        const dirs: Array<[string, V3, string]> = [
          ["x", [1, 0, 0], AXIS_COLORS.x],
          ["y", [0, 1, 0], AXIS_COLORS.y],
          ["z", [0, 0, 1], AXIS_COLORS.z],
        ];
        for (const [name, dir, color] of dirs) {
          const tip = toScreen(
            projectPoint([o.at[0] + dir[0] * L, o.at[1] + dir[1] * L, o.at[2] + dir[2] * L], view),
          );
          ctx.strokeStyle = color;
          ctx.lineWidth = 1.6;
          ctx.setLineDash([]);
          ctx.beginPath();
          ctx.moveTo(oo.x, oo.y);
          ctx.lineTo(tip.x, tip.y);
          ctx.stroke();
          for (let tk = 1; tk <= (spec.axes.ticks ?? 0); tk++) {
            const tp = toScreen(
              projectPoint([o.at[0] + dir[0] * tk, o.at[1] + dir[1] * tk, o.at[2] + dir[2] * tk], view),
            );
            ctx.beginPath();
            ctx.arc(tp.x, tp.y, 2, 0, Math.PI * 2);
            ctx.fillStyle = color;
            ctx.fill();
          }
          const ang = Math.atan2(tip.y - oo.y, tip.x - oo.x);
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.moveTo(tip.x + Math.cos(ang) * 9, tip.y + Math.sin(ang) * 9);
          ctx.lineTo(tip.x + Math.cos(ang + 2.5) * 7, tip.y + Math.sin(ang + 2.5) * 7);
          ctx.lineTo(tip.x + Math.cos(ang - 2.5) * 7, tip.y + Math.sin(ang - 2.5) * 7);
          ctx.closePath();
          ctx.fill();
          const lp = toScreen(
            projectPoint(
              [o.at[0] + dir[0] * (L + 0.5), o.at[1] + dir[1] * (L + 0.5), o.at[2] + dir[2] * (L + 0.5)],
              view,
            ),
          );
          haloText(name, lp.x, lp.y, color, "600 13px sans-serif", "center");
        }
      }
    }

    // ③ edges: solid bright blue for visible, dashed grey for occluded
    ctx.lineCap = "round";
    for (const edge of spec.edges) {
      const a = points.get(edge.from);
      const b = points.get(edge.to);
      if (!a || !b) continue;
      const pa = toScreen(projectPoint(a.at, view));
      const pb = toScreen(projectPoint(b.at, view));
      const dimmed = Boolean(focusSet && !focusSet.has(edge.from) && !focusSet.has(edge.to));
      const dashed = edge.style === "dashed";
      ctx.globalAlpha = dimmed ? 0.16 : 1;
      ctx.strokeStyle = dashed ? C.muted : C.edge;
      ctx.lineWidth = dashed ? 1.8 : 2.6;
      ctx.setLineDash(dashed ? [7, 6] : []);
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
      if (edge.label && !dimmed) {
        haloText(edge.label, (pa.x + pb.x) / 2 + 6, (pa.y + pb.y) / 2 - 6, C.accent, "600 14px monospace");
      }
    }

    // ③.4 cross section through three points, if the spec asks for it
    if (spec.crossSection) {
      const section = computeCrossSection(
        spec.points.map((p) => ({ id: p.id, at: p.at })),
        spec.edges,
        spec.crossSection.plane,
      );
      if (section && section.poly.length >= 3) {
        const screen = section.poly.map((at) => toScreen(projectPoint(at, view)));
        ctx.beginPath();
        screen.forEach((s, i) => (i === 0 ? ctx.moveTo(s.x, s.y) : ctx.lineTo(s.x, s.y)));
        ctx.closePath();
        ctx.fillStyle = `rgba(${C.face}, 0.3)`;
        ctx.fill();
        ctx.strokeStyle = C.accent;
        ctx.lineWidth = 2.4;
        ctx.setLineDash([6, 4]);
        ctx.stroke();
        ctx.setLineDash([]);
        const cx = screen.reduce((a, s) => a + s.x, 0) / screen.length;
        const cy = screen.reduce((a, s) => a + s.y, 0) / screen.length;
        haloText(spec.crossSection.label || "截面", cx, cy - 4, C.accent, "600 13px sans-serif", "center");
      }
    }

    // ③.5 the requested segment — gold dashed, answers "what is the question asking"
    for (const tgt of spec.targets ?? []) {
      const a = points.get(tgt.from);
      const b = points.get(tgt.to);
      if (!a || !b) continue;
      const pa = toScreen(projectPoint(a.at, view));
      const pb = toScreen(projectPoint(b.at, view));
      ctx.strokeStyle = TARGET_COLOR;
      ctx.lineWidth = 2.8;
      ctx.setLineDash([9, 6]);
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
      ctx.setLineDash([]);
      const label = (tgt.label ?? "").trim() || `${tgt.from}${tgt.to} = ?`;
      haloText(label, (pa.x + pb.x) / 2 + 8, (pa.y + pb.y) / 2 - 8, TARGET_COLOR, "700 15px monospace");
    }

    // ④ points (white core, blue ring) + halo labels
    for (const { p, pr } of projected) {
      const pt2 = toScreen(pr);
      const dimmed = Boolean(focusSet && !focusSet.has(p.id));
      ctx.globalAlpha = dimmed ? 0.16 : 1;
      ctx.beginPath();
      ctx.arc(pt2.x, pt2.y, 5.5, 0, Math.PI * 2);
      ctx.fillStyle = C.edge;
      ctx.globalAlpha = dimmed ? 0.16 : 0.35;
      ctx.fill();
      ctx.globalAlpha = dimmed ? 0.16 : 1;
      ctx.beginPath();
      ctx.arc(pt2.x, pt2.y, 3, 0, Math.PI * 2);
      ctx.fillStyle = C.point;
      ctx.fill();
      ctx.strokeStyle = C.edge;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      const label = p.label ?? p.id;
      if (label && !dimmed) {
        haloText(label, pt2.x + (p.labelDx ?? 7), pt2.y + (p.labelDy ?? -8), C.ink, "600 15px sans-serif");
      }
      ctx.globalAlpha = 1;
    }
  }, [spec, view, logicalW, logicalH, focus, unfolded, unfoldProgress]);

  return (
    <canvas
      ref={canvasRef}
      className="block w-full"
      style={{
        maxWidth: logicalW,
        marginTop: 12,
        aspectRatio: `${logicalW} / ${logicalH}`,
        touchAction: "none",
        cursor: dragging ? "grabbing" : "grab",
      }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onWheel={onWheel}
      role="img"
      aria-label={ariaLabel}
    />
  );
}

/* ───────────────────────── card wrapper ────────────────────────────────── */

function usableStepView(spec: Scene3DSpec, index: number): SceneView | null {
  const step = spec.steps?.[index];
  const view = step?.view;
  if (!view || !Number.isFinite(view.yaw) || !Number.isFinite(view.pitch)) return null;
  return {
    yaw: view.yaw,
    pitch: view.pitch,
    zoom: view.zoom ?? spec.view?.zoom ?? DEFAULT_VIEW.zoom,
  };
}

function sceneSpecKey(spec: Scene3DSpec): string {
  const raw = JSON.stringify({
    t: spec.title ?? "",
    p: spec.points.map((point) => [point.id, point.at]),
    e: spec.edges.map((edge) => [edge.from, edge.to]),
    s: (spec.steps ?? []).map((step) => step.claim),
  });
  let hash = 0;
  for (let index = 0; index < raw.length; index += 1) {
    hash = (hash * 31 + raw.charCodeAt(index)) | 0;
  }
  return `linkey.scene3d.step.${(hash >>> 0).toString(36)}`;
}

export default function Scene3DRenderer({
  spec: rawSpec,
  title,
}: {
  spec: unknown;
  title?: string;
}) {
  const spec = useMemo(() => coerceScene3DSpec(rawSpec), [rawSpec]);
  const unfoldKey = spec
    ? JSON.stringify({
        p: spec.points.map((p) => [p.id, p.at]),
        e: spec.edges.map((e) => [e.from, e.to]),
        f: spec.faces ?? [],
      })
    : "";
  const [expanded, setExpanded] = useState(false);
  const [manual, setManual] = useState<{ key: string; view: SceneView } | null>(null);
  const [activeStep, setActiveStep] = useState<number | null>(null);
  const [unfolded, setUnfolded] = useState(false);
  const [unfoldProgress, setUnfoldProgress] = useState(0);
  useEffect(() => {
    if (!unfolded) {
      setUnfoldProgress(0);
      return;
    }
    if (
      typeof window === "undefined" ||
      (typeof window.matchMedia === "function" &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches)
    ) {
      setUnfoldProgress(1);
      return;
    }
    let raf = 0;
    const started = performance.now();
    const duration = 420;
    const tick = (now: number) => {
      const p = Math.min(1, (now - started) / duration);
      setUnfoldProgress(p);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [unfolded]);
  const stepStorageKey = useMemo(() => (spec ? sceneSpecKey(spec) : ""), [spec]);
  useEffect(() => {
    if (!spec?.steps?.length || !stepStorageKey) return;
    try {
      const raw = sessionStorage.getItem(stepStorageKey);
      const index = raw === null ? NaN : Number(raw);
      if (Number.isInteger(index) && index >= 0 && index < spec.steps.length) {
        setActiveStep(index);
      }
    } catch {
      /* storage unavailable */
    }
    // Restore once per spec; the key changes when the figure changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stepStorageKey]);

  /* 可调参数（2026-11-24）：1–3 个滑杆组成控制台，几何校验仍按默认位置。 */
  const params = useMemo(() => scene3DParams(spec), [spec]);
  const paramKey = scene3DParamsKey(params);
  const [paramState, setParamState] = useState<{ key: string; ts: number[] } | null>(null);
  const paramTs = paramState && paramState.key === paramKey ? paramState.ts : scene3DParamDefaults(params);
  const setParamT = useCallback(
    (index: number, t: number) => {
      const clamped = Math.max(0, Math.min(1, t));
      setParamState((prev) => {
        const base = prev && prev.key === paramKey ? prev.ts : scene3DParamDefaults(params);
        return { key: paramKey, ts: base.map((value, i) => (i === index ? clamped : value)) };
      });
    },
    [paramKey, params],
  );
  const drawnSpec = useMemo(
    () => (spec && params.length ? { ...spec, points: applyScene3DParams(spec.points, params, paramTs) } : spec),
    [spec, params, paramTs],
  );
  const canUnfold = useMemo(
    () =>
      !!spec &&
      computeUnfoldNet(
        spec.points.map((p) => ({ id: p.id, at: p.at })),
        spec.faces,
      ) !== null,
    [spec],
  );
  useEffect(() => {
    setUnfolded(false);
  }, [unfoldKey]);

  const baseView: SceneView = spec
    ? {
        yaw: spec.view?.yaw ?? DEFAULT_VIEW.yaw,
        pitch: spec.view?.pitch ?? DEFAULT_VIEW.pitch,
        zoom: spec.view?.zoom ?? DEFAULT_VIEW.zoom,
      }
    : DEFAULT_VIEW;
  const baseKey = spec ? `${spec.points.length}:${spec.edges.length}` : "-";
  const view = manual && manual.key === baseKey ? manual.view : baseView;
  const setView = useCallback(
    (next: SceneView) => setManual({ key: baseKey, view: next }),
    [baseKey],
  );
  const reset = useCallback(() => {
    setManual(null);
    setActiveStep(null);
    setUnfolded(false);
    try {
      if (stepStorageKey) sessionStorage.removeItem(stepStorageKey);
    } catch {
      /* ignore */
    }
  }, [stepStorageKey]);

  useEffect(() => {
    if (!expanded) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setExpanded(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [expanded]);

  const { t } = useTranslation();

  if (!spec) {
    return (
      <div className="p-4 text-sm text-red-600">
        {t("This 3D figure payload is malformed and cannot be rendered.")}
      </div>
    );
  }

  const report = verifyScene3D(spec);
  const checksGiven = (spec.checks ?? []).length > 0;
  const renderable = !checksGiven || report.ok;

  const figureBody = (large: boolean) => (
    <>
      {!large && spec.title ? (
        <figcaption className="mb-1 text-[13px] font-medium text-[var(--foreground)]">{spec.title}</figcaption>
      ) : null}
      {spec.question ? (
        <p className="mb-2 rounded-lg border border-[var(--border)] bg-[var(--muted)]/35 px-2.5 py-1.5 text-[12px] leading-relaxed text-[var(--foreground)]">
          <span className="mr-1 font-semibold text-[var(--primary)]">{t("Think first")} ·</span>
          {spec.question}
        </p>
      ) : null}
      {checksGiven && !report.ok ? (
        <p className="text-[12px] leading-relaxed text-[var(--muted-foreground)]" role="status">
          {t(
            "This figure did not pass its geometry checks ({{passed}}/{{total}}) — trust the problem text over the drawn shape.",
            { passed: report.passed, total: report.passed + report.failed },
          )}
        </p>
      ) : null}
      {renderable ? (
        <SceneCanvas
          spec={drawnSpec ?? spec}
          view={view}
          setView={setView}
          logicalW={large ? 940 : 560}
          logicalH={large ? 560 : 340}
          ariaLabel={spec.title || t("Solid figure (drag to rotate)")}
          focus={activeStep !== null ? spec.steps?.[activeStep]?.focus : undefined}
          unfolded={unfolded}
          unfoldProgress={unfoldProgress}
        />
      ) : null}
      {params.length ? (
        <div className="mt-1 space-y-1.5" data-scene3d-console={params.length}>
          {params.map((param, index) => {
            const id = `viz-scene3d-param-${param.point}-${index}`;
            const value = paramTs[index] ?? 0;
            const text = param.label || t("Drag to change the position");
            return (
              <div
                key={id}
                className="flex items-center gap-2 text-[12px] text-[var(--muted-foreground)]"
                data-scene3d-param={param.point}
              >
                <label htmlFor={id} className="whitespace-nowrap">
                  {text}
                </label>
                <input
                  id={id}
                  type="range"
                  min={0}
                  max={1}
                  step={0.01}
                  value={value}
                  onChange={(e) => setParamT(index, Number(e.target.value))}
                  className="min-w-[120px] flex-1 accent-[var(--primary)]"
                  aria-label={text}
                />
                <span className="min-w-[56px] text-right font-semibold tabular-nums text-[var(--foreground)]">
                  {paramDisplay(param, value)}
                </span>
              </div>
            );
          })}
        </div>
      ) : null}
      {spec.steps && spec.steps.length > 0 ? (
        <ol className="mt-2 flex flex-wrap gap-1.5" aria-label={t("Step path")}>
          {spec.steps.map((step, index) => {
            const active = activeStep === index;
            return (
              <li key={`${index}-${step.claim}`}>
                <button
                  type="button"
                  data-scene3d-step={index}
                  aria-pressed={active}
                  onClick={() => {
                    setActiveStep(index);
                    try {
                      if (stepStorageKey) sessionStorage.setItem(stepStorageKey, String(index));
                    } catch {
                      /* ignore */
                    }
                    const next = usableStepView(spec, index);
                    if (next) setManual({ key: baseKey, view: next });
                  }}
                  className={`inline-flex max-w-full items-start gap-1 rounded-lg border px-2 py-1 text-left text-[11.5px] leading-snug transition-colors ${
                    active
                      ? "border-[var(--primary)] bg-[var(--primary)]/10 text-[var(--foreground)]"
                      : "border-[var(--border)] text-[var(--muted-foreground)] hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
                  }`}
                >
                  <span className={`font-semibold ${active ? "text-[var(--primary)]" : ""}`}>{index + 1}.</span>
                  <span>{step.claim}</span>
                </button>
              </li>
            );
          })}
        </ol>
      ) : null}
      {activeStep !== null && spec.steps?.[activeStep]?.question ? (
        <p className="mt-1.5 rounded-lg border border-[var(--border)] bg-[var(--muted)]/30 px-2.5 py-1.5 text-[12px] leading-relaxed text-[var(--foreground)]">
          <span className="mr-1 font-semibold text-[var(--primary)]">{t("Think first")} ·</span>
          {spec.steps[activeStep].question}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={reset}
          className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-[var(--border)] px-2 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
        >
          <RotateCcw size={12} strokeWidth={2} />
          {t("Reset view")}
        </button>
        {canUnfold ? (
          <button
            type="button"
            onClick={() => setUnfolded((v) => !v)}
            aria-pressed={unfolded}
            className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-[var(--border)] px-2 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
          >
            {unfolded ? t("Fold back") : t("Unfold net")}
          </button>
        ) : null}
        {!large && (
          <button
            type="button"
            onClick={() => setExpanded(true)}
            className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-[var(--border)] px-2 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
          >
            <Maximize2 size={12} strokeWidth={2} />
            {t("Expand")}
          </button>
        )}
        <span className="text-[11.5px] text-[var(--muted-foreground)]">{t("Drag to rotate · scroll to zoom")}</span>
        {checksGiven ? (
          <span
            className="ml-auto rounded-md px-1.5 py-0.5 text-[10.5px] font-medium"
            style={
              report.ok
                ? { background: "rgba(63,164,85,0.12)", color: "#2f7d3f" }
                : { background: "rgba(224,82,82,0.12)", color: "#b04141" }
            }
            role="status"
          >
            {report.ok
              ? t("Geometry checks {{passed}}/{{total}} ✓", {
                  passed: report.passed,
                  total: report.passed + report.failed,
                })
              : t("Geometry checks failed {{passed}}/{{total}}", {
                  passed: report.passed,
                  total: report.passed + report.failed,
                })}
          </span>
        ) : null}
      </div>
      {spec.caption ? (
        <figcaption className="text-[12px] text-[var(--muted-foreground)]">{spec.caption}</figcaption>
      ) : null}
    </>
  );

  return (
    <figure className="flex w-full flex-col gap-2 rounded-xl border border-[var(--border)] bg-[var(--popover)] p-3">
      {figureBody(false)}
      {expanded &&
        createPortal(
          <div
            className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/70 p-4"
            role="dialog"
            aria-modal="true"
            aria-label={spec.title || t("Expanded 3D figure")}
            onClick={() => setExpanded(false)}
          >
            <figure
              className="flex max-h-[88vh] w-full max-w-[min(92vw,1020px)] flex-col gap-2 overflow-auto rounded-2xl p-4"
              style={{ background: C.panel, color: C.ink }}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center justify-between">
                <span className="text-[13.5px] font-medium">{title || spec.title}</span>
                <button
                  type="button"
                  onClick={() => setExpanded(false)}
                  className="rounded-lg p-1.5 transition-colors hover:bg-black/5"
                  aria-label={t("Close")}
                >
                  <X size={16} strokeWidth={2} />
                </button>
              </div>
              {figureBody(true)}
              <div className="flex flex-wrap gap-x-4 gap-y-1 px-1 pb-1 text-[11px]" style={{ color: C.muted }}>
                <span>
                  <span className="mr-1.5 inline-block w-6 border-t-2.5 border-t-[#1d5bd8] align-middle" />
                  {t("solid = visible edge")}
                </span>
                <span>
                  <span className="mr-1.5 inline-block w-6 border-t-2 border-t-dashed border-t-[#8a93a5] align-middle" />
                  {t("dashed = hidden edge")}
                </span>
                <span>
                  <span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full border-2 border-[#1d5bd8] bg-white align-middle" />
                  {t("vertex")}
                </span>
                {(spec.targets ?? []).length > 0 ? (
                  <span>
                    <span className="mr-1.5 inline-block w-3.5 border-t-2.5 border-t-[#B7791F] align-middle" />
                    {t("requested segment")}
                  </span>
                ) : null}
              </div>
            </figure>
          </div>,
          document.body,
        )}
    </figure>
  );
}
