"use client";

import { useEffect, useRef, useState } from "react";

export interface MoleculeSpec {
  kind: "molecule";
  title?: string;
  caption?: string;
  name?: string;
  formula?: string;
  style?: "ball_stick" | "stick" | "spacefill" | "line";
  auto_spin?: boolean;
  format?: string;
  data?: string;
  atoms?: Array<{
    element: string;
    x: number;
    y: number;
    z: number;
    label?: string;
  }>;
  bonds?: Array<{ a: number; b: number; order?: number }>;
  computed?: { atom_count?: number; bond_count?: number; raw_format?: string };
}

type ViewerLike = {
  addModel: (data: string, format: string) => ModelLike;
  setStyle: (sel: Record<string, unknown>, style: Record<string, unknown>) => void;
  zoomTo: () => void;
  render: () => void;
  resize: () => void;
  spin: (axis: string | boolean, speed?: number) => void;
  addLabel?: (text: string, options: Record<string, unknown>) => void;
  clear?: () => void;
};

type ModelLike = {
  setStyle: (sel: Record<string, unknown>, style: Record<string, unknown>) => void;
};

function threeStyle(style: string): { stick?: Record<string, unknown>; sphere?: Record<string, unknown>; line?: Record<string, unknown> } {
  if (style === "stick") return { stick: { radius: 0.24 } };
  if (style === "spacefill") return { sphere: { scale: 1.0 } };
  if (style === "line") return { line: { linewidth: 2 } };
  return { stick: { radius: 0.16 }, sphere: { scale: 0.27 } };
}

export default function MoleculeRenderer({ spec }: { spec: unknown }) {
  const molecule = spec as MoleculeSpec | undefined;
  const mountRef = useRef<HTMLDivElement | null>(null);
  const viewerRef = useRef<ViewerLike | null>(null);
  const modelRef = useRef<ModelLike | null>(null);
  const [style, setStyle] = useState<MoleculeSpec["style"]>(molecule?.style ?? "ball_stick");
  const [spinning, setSpinning] = useState(molecule?.auto_spin !== false);
  const [status, setStatus] = useState<"loading" | "ready" | "unsupported" | "error">("loading");
  const [errorText, setErrorText] = useState("");

  const structureData = typeof molecule?.data === "string" ? molecule.data : "";
  const structureFormat: string = molecule?.format || "sdf";

  useEffect(() => {
    const mount = mountRef.current;
    const payloadText = structureData;
    if (!mount || !payloadText) return;
    let cancelled = false;
    let observer: ResizeObserver | null = null;
    viewerRef.current = null;
    modelRef.current = null;
    setStatus("loading");
    setErrorText("");
    mount.innerHTML = "";

    if (typeof window === "undefined" || typeof WebGLRenderingContext === "undefined") {
      setStatus("unsupported");
      return;
    }
    const probe = document.createElement("canvas");
    const gl = probe.getContext("webgl2") || probe.getContext("webgl");
    if (!gl) {
      setStatus("unsupported");
      return;
    }

    (async () => {
      try {
        const mod = (await import("3dmol")) as unknown as {
          createViewer?: (el: HTMLElement, cfg?: Record<string, unknown>) => ViewerLike;
          default?: { createViewer?: (el: HTMLElement, cfg?: Record<string, unknown>) => ViewerLike };
        };
        const createViewer = mod.createViewer ?? mod.default?.createViewer;
        if (!createViewer) throw new Error("3Dmol createViewer is unavailable");
        if (cancelled) return;
        const host = document.createElement("div");
        host.style.width = "100%";
        host.style.height = "100%";
        host.style.position = "relative";
        mount.appendChild(host);
        const viewer = createViewer(host, { backgroundColor: "#f6f8fb" });
        if (cancelled) {
          viewer.clear?.();
          return;
        }
        viewerRef.current = viewer;
        const model = viewer.addModel(payloadText, structureFormat);
        modelRef.current = model;
        model.setStyle({}, threeStyle(style ?? "ball_stick"));
        for (const atom of molecule?.atoms ?? []) {
          if (!atom.label) continue;
          viewer.addLabel?.(atom.label, {
            position: { x: atom.x, y: atom.y, z: atom.z },
            fontSize: 12,
            fontColor: "#22303f",
            backgroundColor: "rgba(255,255,255,0.82)",
            backgroundOpacity: 0.8,
            showBackground: true,
          });
        }
        viewer.zoomTo();
        viewer.render();
        if (spinning) viewer.spin("y", 0.7);
        observer = new ResizeObserver(() => {
          viewer.resize();
          viewer.render();
        });
        observer.observe(mount);
        setStatus("ready");
      } catch (err) {
        if (!cancelled) {
          setStatus("error");
          setErrorText(err instanceof Error ? err.message : "3Dmol 初始化失败");
        }
      }
    })();

    return () => {
      cancelled = true;
      observer?.disconnect();
      try {
        viewerRef.current?.spin(false);
        viewerRef.current?.clear?.();
      } catch {
        /* ignore cleanup errors */
      }
      viewerRef.current = null;
      modelRef.current = null;
      mount.innerHTML = "";
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structureData, structureFormat]);

  // Apply style changes without rebuilding the viewer.
  useEffect(() => {
    const model = modelRef.current;
    const viewer = viewerRef.current;
    if (!model || !viewer) return;
    model.setStyle({}, threeStyle(style ?? "ball_stick"));
    viewer.render();
  }, [style]);

  // Apply spin toggle without rebuilding the viewer.
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || status !== "ready") return;
    if (spinning) viewer.spin("y", 0.7);
    else viewer.spin(false);
  }, [spinning, status]);

  if (!molecule || molecule.kind !== "molecule") return null;

  const atomCount = molecule.computed?.atom_count ?? molecule.atoms?.length ?? 0;
  const bondCount = molecule.computed?.bond_count ?? molecule.bonds?.length ?? 0;

  return (
    <figure className="k12-diagram space-y-2" data-diagram="molecule" data-verify="pass">
      {molecule.title ? <figcaption className="k12-diagram__title">{molecule.title}</figcaption> : null}
      <div className="relative overflow-hidden rounded-xl border border-[var(--border)] bg-[#f6f8fb]">
        <div
          ref={mountRef}
          data-molecule3d="3dmol"
          role="img"
          aria-label={molecule.title || molecule.name || "分子三维结构"}
          className="h-[430px] w-full"
        />
        {status === "loading" ? (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-[var(--muted-foreground)]">
            正在加载分子 3D 渲染器…
          </div>
        ) : null}
        {status === "unsupported" || status === "error" ? (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 bg-[#f6f8fb] px-6 text-center text-xs text-[var(--muted-foreground)]">
            <strong className="text-sm text-[var(--foreground)]">{molecule.formula || molecule.name || "分子结构"}</strong>
            <span>
              {status === "unsupported"
                ? "当前环境不支持 WebGL，无法显示三维分子结构。"
                : `分子渲染器加载失败：${errorText}`}
            </span>
          </div>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--muted-foreground)]">
        <span>
          {molecule.name ? `${molecule.name}` : "分子结构"}
          {molecule.formula ? ` · ${molecule.formula}` : ""}
          {atomCount ? ` · ${atomCount} 个原子` : ""}
          {bondCount ? ` · ${bondCount} 个键` : ""}
          {" · 拖动旋转 · 滚轮缩放"}
        </span>
        <div className="flex flex-wrap items-center gap-1.5">
          {(["ball_stick", "stick", "spacefill"] as const).map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setStyle(item)}
              className={`rounded-md border px-2 py-1 transition ${
                style === item
                  ? "border-[#b05a32] bg-[#f3e5d8] text-[#7a3419]"
                  : "border-[var(--border)] hover:text-[var(--foreground)]"
              }`}
            >
              {item === "ball_stick" ? "球棍" : item === "stick" ? "棍棒" : "空间填充"}
            </button>
          ))}
          <button
            type="button"
            onClick={() => setSpinning((value) => !value)}
            className="rounded-md border border-[var(--border)] px-2 py-1 hover:text-[var(--foreground)]"
          >
            {spinning ? "暂停旋转" : "自动旋转"}
          </button>
        </div>
      </div>
      {molecule.caption ? <figcaption className="k12-diagram__caption">{molecule.caption}</figcaption> : null}
    </figure>
  );
}
