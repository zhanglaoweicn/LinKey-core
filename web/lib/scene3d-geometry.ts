/**
 * Pure 3D wireframe geometry helpers shared by the Scene3D renderers.
 *
 * - computeUnfoldNet: lay a convex polyhedron's planar faces out flat into a
 *   net (2D) by BFS across shared edges; deterministic, no deps. Returns null
 *   when faces are missing/non-planar/disconnected so callers hide the action.
 * - computeCrossSection: intersect a plane (through 3 spec points) with the
 *   wireframe edges, returning the ordered section polygon.
 */

export type V3 = [number, number, number];
export type P2 = [number, number];

export interface Point3D {
  id: string;
  at: V3;
}

export interface FaceNet {
  ids: string[];
  poly: P2[];
}

export interface CrossSectionResult {
  poly: V3[];
  hits: Array<{ edge: [string, string]; t: number; point: V3 }>;
}

const EPS = 1e-9;

const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a: V3, b: V3): V3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a: V3, k: number): V3 => [a[0] * k, a[1] * k, a[2] * k];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: V3, b: V3): V3 => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
const norm = (a: V3) => Math.hypot(a[0], a[1], a[2]);
const unit = (a: V3): V3 | null => {
  const n = norm(a);
  return n > EPS ? [a[0] / n, a[1] / n, a[2] / n] : null;
};

function edgeKey(a: string, b: string): string {
  return a < b ? `${a}\u0000${b}` : `${b}\u0000${a}`;
}

function polygonSignedArea(poly: P2[]): number {
  let area = 0;
  for (let i = 0; i < poly.length; i += 1) {
    const a = poly[i];
    const b = poly[(i + 1) % poly.length];
    area += a[0] * b[1] - b[0] * a[1];
  }
  return area / 2;
}

function centroid2(poly: P2[]): P2 {
  const n = Math.max(1, poly.length);
  return [
    poly.reduce((sum, p) => sum + p[0], 0) / n,
    poly.reduce((sum, p) => sum + p[1], 0) / n,
  ];
}

function sideOfLine(a: P2, b: P2, p: P2): number {
  return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
}

function reflectAcrossLine(p: P2, a: P2, b: P2): P2 {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy || 1;
  const t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2;
  const foot: P2 = [a[0] + dx * t, a[1] + dy * t];
  return [2 * foot[0] - p[0], 2 * foot[1] - p[1]];
}

interface FaceLocal {
  ids: string[];
  local: Map<string, P2>;
}

function localFace(ids: string[], lookup: Map<string, V3>): FaceLocal | null {
  if (ids.length < 3) return null;
  const unique = Array.from(new Set(ids));
  if (unique.length !== ids.length) return null;
  const pts = ids.map((id) => lookup.get(id));
  if (pts.some((p) => !p)) return null;
  const v0 = pts[0] as V3;
  const v1 = pts[1] as V3;
  const v2 = pts[2] as V3;
  const normal = cross(sub(v1, v0), sub(v2, v0));
  const n = unit(normal);
  if (!n) return null;
  const e1 = unit(sub(v1, v0));
  if (!e1) return null;
  const e2 = unit(cross(n, e1));
  if (!e2) return null;
  let maxEdge = 0;
  for (let i = 0; i < pts.length; i += 1) {
    for (let j = i + 1; j < pts.length; j += 1) {
      maxEdge = Math.max(maxEdge, norm(sub(pts[i] as V3, pts[j] as V3)));
    }
  }
  const planarTol = Math.max(maxEdge * 0.02, 1e-6);
  const local = new Map<string, P2>();
  for (let i = 0; i < pts.length; i += 1) {
    const p = pts[i] as V3;
    const rel = sub(p, v0);
    if (Math.abs(dot(rel, n)) > planarTol) return null; // not planar
    local.set(ids[i], [dot(rel, e1), dot(rel, e2)]);
  }
  return { ids, local };
}

/**
 * Unfold planar faces into a 2D net across shared edges.
 * The root face keeps its local coordinates; every adjacent face is rotated
 * so the shared edge matches and then reflected (if needed) to the outside.
 */
export function computeUnfoldNet(
  points: Point3D[],
  faces: Array<{ ids?: string[]; vertices?: string[] }> | undefined,
): FaceNet[] | null {
  const lookup = new Map(points.map((p) => [p.id, p.at]));
  const rawFaces: string[][] = [];
  for (const face of faces ?? []) {
    const ids = Array.isArray(face.ids)
      ? face.ids
      : Array.isArray(face.vertices)
        ? face.vertices
        : [];
    if (!Array.isArray(ids) || ids.length < 3) continue;
    const clean = ids.map(String);
    if (clean.every((id) => lookup.has(id))) rawFaces.push(clean);
  }
  if (rawFaces.length < 2) return null;
  const locals: FaceLocal[] = [];
  for (const ids of rawFaces) {
    const local = localFace(ids, lookup);
    if (!local) return null;
    locals.push(local);
  }

  // Edge adjacency (only edges shared by exactly two faces).
  const edgeFaces = new Map<string, number[]>();
  locals.forEach((face, index) => {
    for (let i = 0; i < face.ids.length; i += 1) {
      const key = edgeKey(face.ids[i], face.ids[(i + 1) % face.ids.length]);
      const list = edgeFaces.get(key) ?? [];
      list.push(index);
      edgeFaces.set(key, list);
    }
  });

  const placed: Array<Map<string, P2> | null> = locals.map(() => null);
  const queue: number[] = [];
  placed[0] = new Map(locals[0].local);
  queue.push(0);
  let visited = 1;
  while (queue.length) {
    const parentIndex = queue.shift() as number;
    const parentIds = locals[parentIndex].ids;
    for (let i = 0; i < parentIds.length; i += 1) {
      const u = parentIds[i];
      const v = parentIds[(i + 1) % parentIds.length];
      const key = edgeKey(u, v);
      const neighbors = edgeFaces.get(key) ?? [];
      const childIndex = neighbors.find((idx) => idx !== parentIndex);
      if (childIndex === undefined || childIndex === parentIndex || placed[childIndex]) continue;
      const parentCoords = placed[parentIndex];
      const child = locals[childIndex];
      const childCoords = child.local;
      if (!parentCoords || !childCoords.has(u) || !childCoords.has(v)) return null;
      const pu = parentCoords.get(u) as P2;
      const pv = parentCoords.get(v) as P2;
      // Parent edge direction, normalised orientation to the child's edge order.
      const parentAng = Math.atan2(pv[1] - pu[1], pv[0] - pu[0]);
      const cu = childCoords.get(u) as P2;
      const cv = childCoords.get(v) as P2;
      // Child local polygon orientation may run the shared edge in the same or
      // opposite direction; rotate so u→v aligns, which also aligns directions.
      const childAng = Math.atan2(cv[1] - cu[1], cv[0] - cu[0]);
      const rot = parentAng - childAng;
      const cosR = Math.cos(rot);
      const sinR = Math.sin(rot);
      const rotate = (p: P2): P2 => [p[0] * cosR - p[1] * sinR, p[0] * sinR + p[1] * cosR];
      const shifted = rotate(cu);
      const tx = pu[0] - shifted[0];
      const ty = pu[1] - shifted[1];
      const mapped = new Map<string, P2>();
      for (const [id, point] of childCoords) {
        const r = rotate(point);
        mapped.set(id, [r[0] + tx, r[1] + ty]);
      }
      // Keep the child on the opposite side of the shared edge from the parent.
      const parentCentroid = centroid2(parentIds.map((id) => parentCoords.get(id) as P2));
      const childCentroid = centroid2(child.ids.map((id) => mapped.get(id) as P2));
      const parentSide = sideOfLine(pu, pv, parentCentroid);
      const childSide = sideOfLine(pu, pv, childCentroid);
      if (parentSide * childSide > 0) {
        for (const [id, point] of mapped) mapped.set(id, reflectAcrossLine(point, pu, pv));
      }
      placed[childIndex] = mapped;
      visited += 1;
      queue.push(childIndex);
    }
  }
  if (visited !== locals.length) return null;

  const nets: FaceNet[] = locals.map((face, index) => {
    const coords = placed[index] as Map<string, P2>;
    const poly = face.ids.map((id) => coords.get(id) as P2);
    if (polygonSignedArea(poly) < 0) poly.reverse();
    return { ids: face.ids, poly };
  });
  return nets;
}

/** Intersect the plane through three point ids with the wireframe edges. */
export function computeCrossSection(
  points: Point3D[],
  edges: Array<{ from: string; to: string }> | undefined,
  plane: [string, string, string] | string[] | undefined,
): CrossSectionResult | null {
  if (!Array.isArray(plane) || plane.length !== 3) return null;
  const lookup = new Map(points.map((p) => [p.id, p.at]));
  const ids = plane.map(String);
  if (new Set(ids).size !== 3) return null;
  const p0 = lookup.get(ids[0]);
  const p1 = lookup.get(ids[1]);
  const p2 = lookup.get(ids[2]);
  if (!p0 || !p1 || !p2) return null;
  const normal = cross(sub(p1, p0), sub(p2, p0));
  const nLen = norm(normal);
  if (nLen <= EPS) return null;
  const n = mul(normal, 1 / nLen);
  const seenEdges = new Set<string>();
  let scale = 1;
  for (const e of edges ?? []) {
    const a = lookup.get(String(e.from));
    const b = lookup.get(String(e.to));
    if (a && b) scale = Math.max(scale, norm(sub(b, a)));
  }
  const eps = Math.max(1e-7, scale * 1e-5);
  const hits: CrossSectionResult["hits"] = [];
  for (const e of edges ?? []) {
    const from = String(e.from);
    const to = String(e.to);
    const key = edgeKey(from, to);
    if (from === to || seenEdges.has(key)) continue;
    seenEdges.add(key);
    const a = lookup.get(from);
    const b = lookup.get(to);
    if (!a || !b) continue;
    const da = dot(sub(a, p0), n);
    const db = dot(sub(b, p0), n);
    if (Math.abs(da) <= eps && Math.abs(db) <= eps) continue; // edge lies in plane
    if (da > eps && db > eps) continue;
    if (da < -eps && db < -eps) continue;
    const denom = da - db;
    if (Math.abs(denom) <= EPS) continue;
    let t = da / denom;
    if (t < -1e-6 || t > 1 + 1e-6) continue;
    t = Math.max(0, Math.min(1, t));
    const point = add(a, mul(sub(b, a), t));
    if (hits.some((h) => norm(sub(h.point, point)) <= eps * 4)) continue;
    hits.push({ edge: [from, to], t, point });
  }
  if (hits.length < 3) return null;
  // Order vertices around the section centroid in the plane basis.
  const center = hits.reduce(
    (acc, h) => add(acc, mul(h.point, 1 / hits.length)),
    [0, 0, 0] as V3,
  );
  const e1 = unit(sub(p1, p0)) as V3;
  const e2 = unit(cross(n, e1)) as V3;
  const ordered = [...hits].sort((a, b) => {
    const ra = sub(a.point, center);
    const rb = sub(b.point, center);
    return Math.atan2(dot(ra, e2), dot(ra, e1)) - Math.atan2(dot(rb, e2), dot(rb, e1));
  });
  return { poly: ordered.map((h) => h.point), hits };
}

/** Fit a set of 2D net points into a canvas box (centered, preserving aspect). */
export function fitNetView(
  nets: FaceNet[],
  width: number,
  height: number,
  pad = 48,
): { toScreen: (p: P2) => P2; scale: number } | null {
  const pts = nets.flatMap((net) => net.poly);
  if (!pts.length) return null;
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const spanX = Math.max(1e-6, maxX - minX);
  const spanY = Math.max(1e-6, maxY - minY);
  const scale = Math.min((width - pad * 2) / spanX, (height - pad * 2) / spanY);
  const cx = (minX + maxX) / 2;
  const cy = (minY + maxY) / 2;
  return {
    scale,
    // net y is up (math coordinates) → canvas y down
    toScreen: (p) => [width / 2 + (p[0] - cx) * scale, height / 2 - (p[1] - cy) * scale],
  };
}
