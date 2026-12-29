"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { GeoMapSpec } from "./GeoMapRenderer";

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

function elevationAt(grid: NonNullable<GeoMapSpec["grid"]>, u: number, v: number) {
  const rows = grid.elevations.length;
  const cols = grid.elevations[0]?.length ?? 0;
  if (rows < 2 || cols < 2) return grid.elevations[0]?.[0] ?? 0;
  const fc = Math.max(0, Math.min(cols - 1, u * (cols - 1)));
  const fr = Math.max(0, Math.min(rows - 1, v * (rows - 1)));
  const c0 = Math.min(cols - 2, Math.floor(fc));
  const r0 = Math.min(rows - 2, Math.floor(fr));
  const tx = fc - c0;
  const ty = fr - r0;
  const a = grid.elevations[r0][c0];
  const b = grid.elevations[r0][c0 + 1];
  const d = grid.elevations[r0 + 1][c0];
  const e = grid.elevations[r0 + 1][c0 + 1];
  return a * (1 - tx) * (1 - ty) + b * tx * (1 - ty) + d * (1 - tx) * ty + e * tx * ty;
}

function makeLabelSprite(text: string, color = "#22303f") {
  const canvas = document.createElement("canvas");
  const width = 256;
  const height = 80;
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = "rgba(255,255,255,0.9)";
    ctx.strokeStyle = "rgba(60,80,100,0.35)";
    ctx.lineWidth = 2;
    const w = Math.min(width - 6, 24 + text.length * 28);
    const x = (width - w) / 2;
    ctx.beginPath();
    ctx.roundRect(x, 10, w, 54, 12);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = color;
    ctx.font = "600 30px system-ui, -apple-system, 'Segoe UI', sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(text, width / 2, 38);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const material = new THREE.SpriteMaterial({ map: texture, depthTest: false, transparent: true });
  const sprite = new THREE.Sprite(material);
  sprite.scale.set(0.72, 0.225, 1);
  sprite.renderOrder = 10;
  return sprite;
}

function elevationColor(t: number) {
  const stops: [number, [number, number, number]][] = [
    [0, [72, 126, 92]],
    [0.32, [126, 166, 98]],
    [0.58, [213, 191, 119]],
    [0.8, [174, 130, 85]],
    [1, [235, 233, 224]],
  ];
  const clamped = Math.max(0, Math.min(1, t));
  for (let i = 0; i < stops.length - 1; i++) {
    const [t0, c0] = stops[i];
    const [t1, c1] = stops[i + 1];
    if (clamped <= t1) {
      const k = (clamped - t0) / Math.max(1e-6, t1 - t0);
      return new THREE.Color(
        (c0[0] + (c1[0] - c0[0]) * k) / 255,
        (c0[1] + (c1[1] - c0[1]) * k) / 255,
        (c0[2] + (c1[2] - c0[2]) * k) / 255,
      );
    }
  }
  return new THREE.Color(0.92, 0.91, 0.88);
}

export default function GeoMapTerrain3D({ spec }: { spec: GeoMapSpec }) {
  const grid = spec.grid;
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const [exaggeration, setExaggeration] = useState(spec.exaggeration ?? 1.8);

  const rows = grid?.elevations.length ?? 0;
  const cols = grid?.elevations[0]?.length ?? 0;
  const flat = useMemo(() => (grid ? grid.elevations.flat() : []), [grid]);
  const minV = flat.length ? Math.min(...flat) : 0;
  const maxV = flat.length ? Math.max(...flat) : 1;

  const specKey = useMemo(
    () => JSON.stringify({
      grid: spec.grid,
      markers: spec.markers,
      section: spec.section,
      show_contours: spec.show_contours,
      exaggeration,
    }),
    [spec.grid, spec.markers, spec.section, spec.show_contours, exaggeration],
  );

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount || !grid || rows < 2 || cols < 2) return;
    if (typeof window === "undefined" || typeof WebGLRenderingContext === "undefined") {
      setUnsupported(true);
      return;
    }
    const probe = document.createElement("canvas");
    const gl = probe.getContext("webgl2") || probe.getContext("webgl");
    if (!gl) {
      setUnsupported(true);
      return;
    }
    setUnsupported(false);

    const width = 2.2;
    const depth = Math.max(0.6, width * ((rows - 1) / Math.max(1, cols - 1)));
    const halfW = width / 2;
    const halfD = depth / 2;
    const span = Math.max(1e-6, maxV - minV);
    const yScale = 0.62 * exaggeration;
    const surfaceY = (value: number) => ((value - minV) / span) * yScale;
    const gridPos = (u: number, v: number) => ({
      x: -halfW + u * width,
      z: -halfD + v * depth,
    });

    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#f6f8fb");

    const camera = new THREE.PerspectiveCamera(42, 1, 0.05, 100);
    camera.position.set(2.7, 2.25, 3.0);
    camera.lookAt(0, 0.22, 0);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    } catch {
      setUnsupported(true);
      return;
    }
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.setAttribute("aria-label", spec.title || "三维地形图");
    mount.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.target.set(0, 0.2, 0);
    controls.minDistance = 2.2;
    controls.maxDistance = 8;
    controls.maxPolarAngle = Math.PI * 0.485;
    controls.update();

    scene.add(new THREE.HemisphereLight(0xffffff, 0x8c9a86, 1.5));
    const sun = new THREE.DirectionalLight(0xffffff, 2.4);
    sun.position.set(3, 5, 2.5);
    scene.add(sun);
    const fill = new THREE.DirectionalLight(0xbcd2ff, 0.8);
    fill.position.set(-3, 2, -3);
    scene.add(fill);

    const root = new THREE.Group();
    scene.add(root);
    const geometries: THREE.BufferGeometry[] = [];
    const materials: THREE.Material[] = [];
    const textures: THREE.Texture[] = [];

    // Heightfield surface with elevation vertex colors.
    const positions: number[] = [];
    const colors: number[] = [];
    const indices: number[] = [];
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const { x, z } = gridPos(c / Math.max(1, cols - 1), r / Math.max(1, rows - 1));
        const y = surfaceY(grid.elevations[r][c]);
        positions.push(x, y, z);
        const color = elevationColor((grid.elevations[r][c] - minV) / span);
        colors.push(color.r, color.g, color.b);
      }
    }
    for (let r = 0; r < rows - 1; r++) {
      for (let c = 0; c < cols - 1; c++) {
        const a = r * cols + c;
        const b = a + 1;
        const d = (r + 1) * cols + c;
        const e = d + 1;
        indices.push(a, d, b, b, d, e);
      }
    }
    const surfaceGeo = new THREE.BufferGeometry();
    surfaceGeo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
    surfaceGeo.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
    surfaceGeo.setIndex(indices);
    surfaceGeo.computeVertexNormals();
    const surfaceMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.92,
      metalness: 0.02,
      side: THREE.DoubleSide,
    });
    const surface = new THREE.Mesh(surfaceGeo, surfaceMat);
    root.add(surface);
    geometries.push(surfaceGeo);
    materials.push(surfaceMat);

    // Solid earth slab beneath the terrain block.
    const slabGeo = new THREE.BoxGeometry(width, 0.12, depth);
    const slabMat = new THREE.MeshStandardMaterial({ color: 0x8c7a62, roughness: 1 });
    const slab = new THREE.Mesh(slabGeo, slabMat);
    slab.position.set(0, -0.06, 0);
    root.add(slab);
    geometries.push(slabGeo);
    materials.push(slabMat);

    // Contour lines lifted slightly above the surface.
    const levels: number[] = [];
    if (spec.show_contours !== false) {
      const step = grid.interval || Math.max(1, span / 8);
      const start = Math.ceil(minV / step) * step;
      for (let value = start; value <= maxV + 1e-9; value += step) {
        levels.push(Number(value.toFixed(6)));
        if (levels.length >= 24) break;
      }
    }
    if (levels.length) {
      const linePositions: number[] = [];
      for (const level of levels) {
        for (let r = 0; r < rows - 1; r++) {
          for (let c = 0; c < cols - 1; c++) {
            const tl = grid.elevations[r][c];
            const tr = grid.elevations[r][c + 1];
            const br = grid.elevations[r + 1][c + 1];
            const bl = grid.elevations[r + 1][c];
            const idx = (tl > level ? 8 : 0) | (tr > level ? 4 : 0) | (br > level ? 2 : 0) | (bl > level ? 1 : 0);
            for (const [e1, e2] of MS_TABLE[idx] ?? []) {
              const point = (edge: number) => {
                let u = c / Math.max(1, cols - 1);
                let v = r / Math.max(1, rows - 1);
                if (edge === 0) u = (c + interp(tl, tr, level)) / Math.max(1, cols - 1);
                else if (edge === 1) {
                  u = (c + 1) / Math.max(1, cols - 1);
                  v = (r + interp(tr, br, level)) / Math.max(1, rows - 1);
                } else if (edge === 2) {
                  u = (c + interp(bl, br, level)) / Math.max(1, cols - 1);
                  v = (r + 1) / Math.max(1, rows - 1);
                } else {
                  v = (r + interp(tl, bl, level)) / Math.max(1, rows - 1);
                }
                const { x, z } = gridPos(u, v);
                return [x, surfaceY(level) + 0.012, z];
              };
              linePositions.push(...point(e1), ...point(e2));
            }
          }
        }
      }
      const contourGeo = new THREE.BufferGeometry();
      contourGeo.setAttribute("position", new THREE.Float32BufferAttribute(linePositions, 3));
      const contourMat = new THREE.LineBasicMaterial({ color: 0x7a4e28, transparent: true, opacity: 0.58 });
      const contours = new THREE.LineSegments(contourGeo, contourMat);
      root.add(contours);
      geometries.push(contourGeo);
      materials.push(contourMat);
    }

    // Surface mesh plus faint wireframe for the heightfield grid.
    const wireGeo = new THREE.WireframeGeometry(surfaceGeo);
    const wireMat = new THREE.LineBasicMaterial({ color: 0x4c5a4c, transparent: true, opacity: 0.12 });
    const wireframe = new THREE.LineSegments(wireGeo, wireMat);
    root.add(wireframe);
    geometries.push(wireGeo);
    materials.push(wireMat);

    // Markers: pin + label sprite attached to the surface.
    const markerMat = new THREE.MeshStandardMaterial({ color: 0xd9532f, roughness: 0.5 });
    materials.push(markerMat);
    (spec.markers ?? []).forEach((marker) => {
      if (!marker.at) return;
      const [u, v] = marker.at;
      const { x, z } = gridPos(u, v);
      const y = surfaceY(elevationAt(grid, u, v));
      const pinGeo = new THREE.CylinderGeometry(0.012, 0.012, 0.22, 8);
      const pin = new THREE.Mesh(pinGeo, markerMat);
      pin.position.set(x, y + 0.11, z);
      root.add(pin);
      geometries.push(pinGeo);
      const dotGeo = new THREE.SphereGeometry(0.038, 16, 12);
      const dot = new THREE.Mesh(dotGeo, markerMat);
      dot.position.set(x, y + 0.23, z);
      root.add(dot);
      geometries.push(dotGeo);
      if (marker.label) {
        const sprite = makeLabelSprite(marker.label, "#7a2f18");
        sprite.position.set(x, y + 0.38, z);
        root.add(sprite);
        if (sprite.material instanceof THREE.SpriteMaterial) {
          materials.push(sprite.material);
          if (sprite.material.map) textures.push(sprite.material.map);
        }
      }
    });

    // Section line + translucent vertical curtain between surface and base.
    if (spec.section) {
      const { from, to, label } = spec.section;
      const samples = 64;
      const linePoints: number[] = [];
      const curtainPositions: number[] = [];
      const curtainIndices: number[] = [];
      const baseY = -0.01;
      for (let i = 0; i <= samples; i++) {
        const k = i / samples;
        const u = from[0] + (to[0] - from[0]) * k;
        const v = from[1] + (to[1] - from[1]) * k;
        const { x, z } = gridPos(u, v);
        const y = surfaceY(elevationAt(grid, u, v)) + 0.018;
        linePoints.push(x, y, z);
        curtainPositions.push(x, y, z, x, baseY, z);
        if (i < samples) {
          const a = i * 2;
          curtainIndices.push(a, a + 1, a + 2, a + 2, a + 1, a + 3);
        }
      }
      const sectionGeo = new THREE.BufferGeometry();
      sectionGeo.setAttribute("position", new THREE.Float32BufferAttribute(linePoints, 3));
      const sectionMat = new THREE.LineBasicMaterial({ color: 0xc23b2e });
      const sectionLine = new THREE.Line(sectionGeo, sectionMat);
      root.add(sectionLine);
      geometries.push(sectionGeo);
      materials.push(sectionMat);

      const curtainGeo = new THREE.BufferGeometry();
      curtainGeo.setAttribute("position", new THREE.Float32BufferAttribute(curtainPositions, 3));
      curtainGeo.setIndex(curtainIndices);
      curtainGeo.computeVertexNormals();
      const curtainMat = new THREE.MeshBasicMaterial({
        color: 0xd85a48,
        transparent: true,
        opacity: 0.18,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      const curtain = new THREE.Mesh(curtainGeo, curtainMat);
      root.add(curtain);
      geometries.push(curtainGeo);
      materials.push(curtainMat);

      if (label) {
        // Put the section label off the midpoint so it does not collide with a
        // centre marker such as 鞍部 when the section crosses the saddle.
        const labelK = 0.72;
        const midU = from[0] + (to[0] - from[0]) * labelK;
        const midV = from[1] + (to[1] - from[1]) * labelK;
        const { x, z } = gridPos(midU, midV);
        const y = surfaceY(elevationAt(grid, midU, midV));
        const sprite = makeLabelSprite(label, "#a42c1f");
        sprite.position.set(x, y + 0.42, z);
        root.add(sprite);
        if (sprite.material instanceof THREE.SpriteMaterial) {
          materials.push(sprite.material);
          if (sprite.material.map) textures.push(sprite.material.map);
        }
      }
    }

    // Base frame outline for orientation.
    const frameGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(width, 0.02, depth));
    const frameMat = new THREE.LineBasicMaterial({ color: 0x7a8798, transparent: true, opacity: 0.5 });
    const frame = new THREE.LineSegments(frameGeo, frameMat);
    frame.position.set(0, 0.01, 0);
    root.add(frame);
    geometries.push(frameGeo);
    materials.push(frameMat);

    const resize = () => {
      const { clientWidth, clientHeight } = mount;
      const w = Math.max(240, clientWidth);
      const h = Math.max(260, clientHeight);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(mount);

    let raf = 0;
    const tick = () => {
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(tick);
    };
    tick();

    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
      controls.dispose();
      geometries.forEach((g) => g.dispose());
      materials.forEach((m) => m.dispose());
      textures.forEach((t) => t.dispose());
      renderer.dispose();
      if (renderer.domElement.parentNode === mount) mount.removeChild(renderer.domElement);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [specKey]);

  if (!grid) return null;

  return (
    <div className="space-y-2">
      <div
        ref={mountRef}
        data-terrain3d="three"
        role="img"
        aria-label={spec.title || "三维地形图"}
        className="h-[460px] w-full overflow-hidden rounded-xl border border-[var(--border)] bg-[#f6f8fb]"
      />
      {unsupported ? (
        <div
          data-terrain-fallback="true"
          className="rounded-lg border border-[var(--border)] bg-[var(--muted)] px-3 py-2 text-[11px] text-[var(--muted-foreground)]"
        >
          当前环境不支持 WebGL 三维视图。等高距 {grid.interval} {grid.unit}，高程范围 {minV.toFixed(0)}–{maxV.toFixed(0)} {grid.unit}。
        </div>
      ) : null}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--muted-foreground)]">
        <span>
          三维地形块 · 高程 {minV.toFixed(0)}–{maxV.toFixed(0)} {grid.unit} · 拖动旋转 · 滚轮缩放 · 右键平移
        </span>
        <label className="flex items-center gap-2">
          <span>垂直夸大</span>
          <input
            type="range"
            min={0.5}
            max={4}
            step={0.1}
            value={exaggeration}
            aria-label="垂直夸大"
            onChange={(e) => setExaggeration(Number(e.target.value))}
            className="w-24"
          />
          <span className="tabular-nums">{exaggeration.toFixed(1)}×</span>
        </label>
      </div>
    </div>
  );
}
