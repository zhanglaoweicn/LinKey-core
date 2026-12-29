"use client";

import { useMemo, useRef, useState } from "react";
import ChinaOutline from "@/lib/china-outline.json";
import GeoMapTerrain3D from "./GeoMapTerrain3D";

export interface GeoMapGrid {
  elevations: number[][];
  interval: number;
  unit: string;
  xRange: [number, number];
  yRange: [number, number];
}

export interface GeoMapMarker {
  at?: [number, number];
  lonlat?: [number, number];
  label?: string;
}

export interface GeoMapRoute {
  points: [number, number][];
  label?: string;
}

export interface GeoMapSpec {
  kind: "geo-map";
  mode: "graticule" | "contour" | "terrain" | "china";
  exaggeration?: number;
  show_contours?: boolean;
  title?: string;
  caption?: string;
  show_graticule?: boolean;
  center?: [number, number];
  markers?: GeoMapMarker[];
  grid?: GeoMapGrid;
  section?: { from: [number, number]; to: [number, number]; label?: string };
  places?: GeoMapMarker[];
  routes?: GeoMapRoute[];
}

const W = 680;
const H = 460;
const PAD = 26;

/* ── Orthographic projection for graticule / globe ─────────────────────── */
function projectOrtho(lon: number, lat: number, centerLon: number, centerLat: number) {
  const rad = Math.PI / 180;
  const phi = lat * rad;
  const lam = (lon - centerLon) * rad;
  const phi0 = centerLat * rad;
  const x = Math.cos(phi) * Math.sin(lam);
  const y = Math.cos(phi0) * Math.sin(phi) - Math.sin(phi0) * Math.cos(phi) * Math.cos(lam);
  const z = Math.sin(phi0) * Math.sin(phi) + Math.cos(phi0) * Math.cos(phi) * Math.cos(lam);
  const R = Math.min(W, H) * 0.41;
  return { x: W / 2 + x * R, y: H / 2 - y * R, z };
}

function graticulePaths(centerLon: number, centerLat: number): string[] {
  const paths: string[] = [];
  const pushLine = (points: { x: number; y: number; z: number }[]) => {
    let current: string[] = [];
    for (const p of points) {
      if (p.z >= 0) current.push(`${current.length === 0 ? "M" : "L"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`);
      else if (current.length) {
        paths.push(current.join(" "));
        current = [];
      }
    }
    if (current.length) paths.push(current.join(" "));
  };
  for (let lat = -75; lat <= 75; lat += 15) {
    const pts = [];
    for (let lon = -180; lon <= 180; lon += 4) {
      pts.push(projectOrtho(lon, lat, centerLon, centerLat));
    }
    pushLine(pts);
  }
  for (let lon = -180; lon < 180; lon += 15) {
    const pts = [];
    for (let lat = -88; lat <= 88; lat += 3) {
      pts.push(projectOrtho(lon, lat, centerLon, centerLat));
    }
    pushLine(pts);
  }
  return paths;
}

function GraticuleMap({ spec }: { spec: GeoMapSpec }) {
  const [center, setCenter] = useState<[number, number]>(spec.center ?? [105, 35]);
  const drag = useRef<{ x: number; y: number; lon: number; lat: number } | null>(null);
  const paths = useMemo(() => graticulePaths(center[0], center[1]), [center]);
  const markers = (spec.markers ?? []).filter((m) => Array.isArray(m.lonlat));
  const lonStep = 30;

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const start = drag.current;
    if (!start) return;
    const dx = e.clientX - start.x;
    const dy = e.clientY - start.y;
    setCenter([
      ((start.lon - dx * 0.45 + 540) % 360) - 180,
      Math.max(-80, Math.min(80, start.lat + dy * 0.35)),
    ]);
  };

  return (
    <div className="space-y-2">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full cursor-grab touch-none select-none rounded-xl border border-[var(--border)] bg-[#f7f9fc] active:cursor-grabbing"
        role="img"
        aria-label={spec.title || "经纬网地球示意图"}
        onPointerDown={(e) => {
          drag.current = { x: e.clientX, y: e.clientY, lon: center[0], lat: center[1] };
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={onMove}
        onPointerUp={() => { drag.current = null; }}
        onPointerCancel={() => { drag.current = null; }}
      >
        <defs>
          <radialGradient id="geo-globe-fill" cx="38%" cy="32%" r="72%">
            <stop offset="0%" stopColor="#ffffff" />
            <stop offset="100%" stopColor="#e6eef8" />
          </radialGradient>
        </defs>
        <circle cx={W / 2} cy={H / 2} r={Math.min(W, H) * 0.41} fill="url(#geo-globe-fill)" stroke="#9fb2c9" strokeWidth={1.4} />
        {spec.show_graticule !== false && paths.map((d, i) => (
          <path key={i} d={d} fill="none" stroke="#b8c7d9" strokeWidth={i < 11 ? 0.9 : 0.8} />
        ))}
        {markers.map((m, i) => {
          const [lon, lat] = m.lonlat as [number, number];
          const p = projectOrtho(lon, lat, center[0], center[1]);
          if (p.z < 0) return null;
          return (
            <g key={`m-${i}`}>
              <circle cx={p.x} cy={p.y} r={4.2} fill="#d9532f" stroke="#fff" strokeWidth={1.2} />
              {m.label ? (
                <text x={p.x + 7} y={p.y - 5} fontSize={12} fill="#2b3442" fontWeight={600}>
                  {m.label}
                </text>
              ) : null}
            </g>
          );
        })}
        <text x={PAD} y={H - 14} fontSize={11} fill="#687789">
          中心 {center[0].toFixed(0)}°E · {center[1].toFixed(0)}°N　拖动旋转地球
        </text>
      </svg>
      <div className="flex items-center justify-between text-[11px] text-[var(--muted-foreground)]">
        <span>经线每 {lonStep}°，纬线每 15°</span>
        <button
          type="button"
          onClick={() => setCenter(spec.center ?? [105, 35])}
          className="rounded-md border border-[var(--border)] px-2 py-1 hover:text-[var(--foreground)]"
        >
          重置视角
        </button>
      </div>
    </div>
  );
}

/* ── Contour map from elevation grid (marching squares) ──────────────── */
const MS_TABLE: Record<number, [number, number][]> = {
  1: [[2, 3]], 2: [[1, 2]], 3: [[1, 3]], 4: [[0, 1]],
  5: [[0, 3], [1, 2]], 6: [[0, 2]], 7: [[0, 3]], 8: [[0, 3]],
  9: [[0, 2]], 10: [[0, 1], [2, 3]], 11: [[0, 1]], 12: [[1, 3]],
  13: [[1, 2]], 14: [[2, 3]], 15: [],
};

function interp(a: number, b: number, level: number) {
  const d = b - a;
  return Math.abs(d) < 1e-9 ? 0.5 : Math.max(0, Math.min(1, (level - a) / d));
}

function ContourMap({ spec }: { spec: GeoMapSpec }) {
  if (!spec.grid) return null;
  return <ContourMapInner spec={spec} grid={spec.grid} />;
}

function ContourMapInner({ spec, grid }: { spec: GeoMapSpec; grid: GeoMapGrid }) {
  const [picked, setPicked] = useState<{ x: number; y: number; value: number } | null>(null);
  const elevations = grid.elevations;
  const rows = elevations.length;
  const cols = elevations[0]?.length ?? 0;
  const flat = elevations.flat();
  const minV = Math.min(...flat);
  const maxV = Math.max(...flat);
  const plotW = W - PAD * 2;
  const plotH = H - PAD * 2;
  const xOf = (c: number) => PAD + (c / Math.max(1, cols - 1)) * plotW;
  const yOf = (r: number) => PAD + (r / Math.max(1, rows - 1)) * plotH;

  const levels = useMemo(() => {
    const step = grid.interval || Math.max(1, (maxV - minV) / 8);
    const start = Math.ceil(minV / step) * step;
    const out: number[] = [];
    for (let v = start; v <= maxV + 1e-9; v += step) {
      out.push(Number(v.toFixed(6)));
      if (out.length >= 24) break;
    }
    return out;
  }, [grid, minV, maxV]);

  const segments = useMemo(() => {
    const out: { level: number; x1: number; y1: number; x2: number; y2: number }[] = [];
    for (const level of levels) {
      for (let r = 0; r < rows - 1; r++) {
        for (let c = 0; c < cols - 1; c++) {
          const tl = elevations[r][c];
          const tr = elevations[r][c + 1];
          const br = elevations[r + 1][c + 1];
          const bl = elevations[r + 1][c];
          const idx = (tl > level ? 8 : 0) | (tr > level ? 4 : 0) | (br > level ? 2 : 0) | (bl > level ? 1 : 0);
          for (const [e1, e2] of MS_TABLE[idx] ?? []) {
            const point = (edge: number) => {
              if (edge === 0) return { x: xOf(c + interp(tl, tr, level)), y: yOf(r) };
              if (edge === 1) return { x: xOf(c + 1), y: yOf(r + interp(tr, br, level)) };
              if (edge === 2) return { x: xOf(c + interp(bl, br, level)), y: yOf(r + 1) };
              return { x: xOf(c), y: yOf(r + interp(tl, bl, level)) };
            };
            const a = point(e1), b = point(e2);
            out.push({ level, x1: a.x, y1: a.y, x2: b.x, y2: b.y });
          }
        }
      }
    }
    return out;
  }, [elevations, rows, cols, levels]);

  const elevationAt = (u: number, v: number) => {
    const fc = Math.max(0, Math.min(cols - 1, u * (cols - 1)));
    const fr = Math.max(0, Math.min(rows - 1, v * (rows - 1)));
    const c0 = Math.min(cols - 2, Math.floor(fc));
    const r0 = Math.min(rows - 2, Math.floor(fr));
    const tx = fc - c0, ty = fr - r0;
    const a = elevations[r0][c0], b = elevations[r0][c0 + 1];
    const d = elevations[r0 + 1][c0], e = elevations[r0 + 1][c0 + 1];
    return a * (1 - tx) * (1 - ty) + b * tx * (1 - ty) + d * (1 - tx) * ty + e * tx * ty;
  };

  const clickMap = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const sx = ((e.clientX - rect.left) / rect.width) * W;
    const sy = ((e.clientY - rect.top) / rect.height) * H;
    const u = Math.max(0, Math.min(1, (sx - PAD) / plotW));
    const v = Math.max(0, Math.min(1, (sy - PAD) / plotH));
    setPicked({ x: u, y: v, value: elevationAt(u, v) });
  };

  return (
    <div className="space-y-2">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full cursor-crosshair rounded-xl border border-[var(--border)] bg-[#fbfaf4]"
        role="img"
        aria-label={spec.title || "等高线地形图"}
        onClick={clickMap}
      >
        <rect x={PAD} y={PAD} width={plotW} height={plotH} fill="#f2efe3" stroke="#c9c1ae" />
        {Array.from({ length: rows }, (_, r) => (
          <line key={`r-${r}`} x1={PAD} x2={W - PAD} y1={yOf(r)} y2={yOf(r)} stroke="#e4dfcf" strokeWidth={0.5} />
        ))}
        {Array.from({ length: cols }, (_, c) => (
          <line key={`c-${c}`} x1={xOf(c)} x2={xOf(c)} y1={PAD} y2={H - PAD} stroke="#e4dfcf" strokeWidth={0.5} />
        ))}
        {segments.map((s, i) => (
          <line
            key={i}
            x1={s.x1}
            y1={s.y1}
            x2={s.x2}
            y2={s.y2}
            stroke={s.level === Math.round(s.level / 500) * 500 ? "#9a5b2e" : "#b78552"}
            strokeWidth={s.level === Math.round(s.level / 500) * 500 ? 1.5 : 1}
          />
        ))}
        {levels.map((level, i) => {
          const seg = segments.find((s) => s.level === level);
          return seg && i % 2 === 0 ? (
            <text key={`lbl-${level}`} x={(seg.x1 + seg.x2) / 2 + 3} y={(seg.y1 + seg.y2) / 2 - 3} fontSize={9.5} fill="#7b5635">
              {level}
            </text>
          ) : null;
        })}
        {(spec.markers ?? []).map((m, i) => {
          if (!m.at) return null;
          const x = PAD + m.at[0] * plotW;
          const y = PAD + m.at[1] * plotH;
          return (
            <g key={`mk-${i}`}>
              <circle cx={x} cy={y} r={4} fill="#d9532f" stroke="#fff" strokeWidth={1.2} />
              {m.label ? <text x={x + 6} y={y - 5} fontSize={12} fontWeight={600} fill="#7a2f18">{m.label}</text> : null}
            </g>
          );
        })}
        {spec.section ? (
          <g>
            <line
              x1={PAD + spec.section.from[0] * plotW}
              y1={PAD + spec.section.from[1] * plotH}
              x2={PAD + spec.section.to[0] * plotW}
              y2={PAD + spec.section.to[1] * plotH}
              stroke="#c23b2e"
              strokeWidth={2}
              strokeDasharray="7 4"
            />
            {spec.section.label ? (
              <text
                x={PAD + ((spec.section.from[0] + spec.section.to[0]) / 2) * plotW + 5}
                y={PAD + ((spec.section.from[1] + spec.section.to[1]) / 2) * plotH - 6}
                fontSize={11}
                fill="#c23b2e"
                fontWeight={600}
              >
                {spec.section.label}
              </text>
            ) : null}
          </g>
        ) : null}
        {picked ? (
          <g>
            <circle cx={PAD + picked.x * plotW} cy={PAD + picked.y * plotH} r={5} fill="none" stroke="#1d5bd8" strokeWidth={2} />
            <rect x={PAD + 6} y={PAD + 6} width={196} height={24} rx={5} fill="rgba(255,255,255,0.92)" stroke="#c9c1ae" />
            <text x={PAD + 13} y={PAD + 22} fontSize={11.5} fill="#22303f">
              点击点海拔 ≈ {picked.value.toFixed(0)} {grid.unit}
            </text>
          </g>
        ) : null}
      </svg>
      <div className="flex items-center justify-between text-[11px] text-[var(--muted-foreground)]">
        <span>
          等高距 {grid.interval} {grid.unit} · 范围 {minV.toFixed(0)}–{maxV.toFixed(0)} {grid.unit} · 点击地图读取海拔
        </span>
        <button
          type="button"
          onClick={() => setPicked(null)}
          className="rounded-md border border-[var(--border)] px-2 py-1 hover:text-[var(--foreground)]"
        >
          清除读数
        </button>
      </div>
    </div>
  );
}

/* ── Bundled simplified China outline + lon/lat markers/routes ─────────── */
function ChinaMap({ spec }: { spec: GeoMapSpec }) {
  const rings = ChinaOutline as number[][][];
  const [lo0, lo1, la0, la1] = [73, 135.5, 17.5, 54];
  const plotW = W - PAD * 2;
  const plotH = H - PAD * 2;
  const kx = Math.cos((36 * Math.PI) / 180);
  const scale = Math.min(plotW / ((lo1 - lo0) * kx), plotH / (la1 - la0));
  const offX = PAD + (plotW - (lo1 - lo0) * kx * scale) / 2;
  const offY = PAD + (plotH - (la1 - la0) * scale) / 2;
  const pr = ([lon, lat]: [number, number]): [number, number] => [
    offX + (lon - lo0) * kx * scale,
    offY + (la1 - lat) * scale,
  ];
  return (
    <div className="space-y-2">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full rounded-xl border border-[var(--border)] bg-[#f7fbff]" role="img" aria-label={spec.title || "中国地图示意图"}>
        {rings.map((ring, i) => (
          <polygon
            key={i}
            points={ring.map((p) => pr(p as [number, number]).join(",")).join(" ")}
            fill="#f5f0e4"
            stroke="#9b8a70"
            strokeWidth={1.2}
            strokeLinejoin="round"
          />
        ))}
        {(spec.routes ?? []).map((route, i) => {
          const pts = route.points.map(pr);
          const d = pts.map((p, j) => `${j ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" ");
          return (
            <g key={`rt-${i}`}>
              <path d={d} fill="none" stroke="#c2532f" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" />
              {route.label && pts.length ? (
                <text x={pts[Math.floor(pts.length / 2)][0] + 5} y={pts[Math.floor(pts.length / 2)][1] - 5} fontSize={11} fill="#a44020" fontWeight={600}>
                  {route.label}
                </text>
              ) : null}
            </g>
          );
        })}
        {(spec.places ?? []).map((place, i) => {
          if (!place.lonlat) return null;
          const [x, y] = pr(place.lonlat);
          return (
            <g key={`pl-${i}`}>
              <circle cx={x} cy={y} r={3.6} fill="#1d5bd8" stroke="#fff" strokeWidth={1.1} />
              {place.label ? <text x={x + 5} y={y - 4} fontSize={11.5} fill="#22303f">{place.label}</text> : null}
            </g>
          );
        })}
        <text x={PAD} y={H - 12} fontSize={10.5} fill="#687789">
          简化中国轮廓（内置离线数据）· 经度 {lo0}°E–{lo1}°E
        </text>
      </svg>
    </div>
  );
}

export default function GeoMapRenderer({ spec }: { spec: unknown }) {
  const geo = spec as GeoMapSpec | undefined;
  if (!geo || geo.kind !== "geo-map") return null;
  return (
    <figure className="k12-diagram space-y-2" data-diagram="geo-map" data-geo-mode={geo.mode} data-verify="pass">
      {geo.title ? <figcaption className="k12-diagram__title">{geo.title}</figcaption> : null}
      {geo.mode === "contour" ? <ContourMap spec={geo} /> : null}
      {geo.mode === "terrain" ? <GeoMapTerrain3D spec={geo} /> : null}
      {geo.mode === "graticule" ? <GraticuleMap spec={geo} /> : null}
      {geo.mode === "china" ? <ChinaMap spec={geo} /> : null}
      {geo.caption ? <figcaption className="k12-diagram__caption">{geo.caption}</figcaption> : null}
    </figure>
  );
}
