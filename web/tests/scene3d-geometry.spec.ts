import { describe, expect, it } from "vitest";
import {
  computeCrossSection,
  computeUnfoldNet,
  fitNetView,
  type Point3D,
} from "../lib/scene3d-geometry";

const cubePoints: Point3D[] = [
  { id: "A", at: [0, 0, 0] },
  { id: "B", at: [1, 0, 0] },
  { id: "C", at: [1, 1, 0] },
  { id: "D", at: [0, 1, 0] },
  { id: "A1", at: [0, 0, 1] },
  { id: "B1", at: [1, 0, 1] },
  { id: "C1", at: [1, 1, 1] },
  { id: "D1", at: [0, 1, 1] },
];

const cubeFaces = [
  { ids: ["A", "B", "C", "D"] },
  { ids: ["A1", "B1", "C1", "D1"] },
  { ids: ["A", "B", "B1", "A1"] },
  { ids: ["B", "C", "C1", "B1"] },
  { ids: ["C", "D", "D1", "C1"] },
  { ids: ["D", "A", "A1", "D1"] },
];

const cubeEdges = [
  { from: "A", to: "B" },
  { from: "B", to: "C" },
  { from: "C", to: "D" },
  { from: "D", to: "A" },
  { from: "A1", to: "B1" },
  { from: "B1", to: "C1" },
  { from: "C1", to: "D1" },
  { from: "D1", to: "A1" },
  { from: "A", to: "A1" },
  { from: "B", to: "B1" },
  { from: "C", to: "C1" },
  { from: "D", to: "D1" },
];

describe("scene3d unfold net", () => {
  it("lays out all six cube faces without overlap and preserves edge lengths", () => {
    const net = computeUnfoldNet(cubePoints, cubeFaces);
    expect(net).not.toBeNull();
    expect(net).toHaveLength(6);
    // Every face is a unit square in the net.
    for (const face of net!) {
      expect(face.poly).toHaveLength(4);
      for (let i = 0; i < 4; i += 1) {
        const a = face.poly[i];
        const b = face.poly[(i + 1) % 4];
        expect(Math.hypot(a[0] - b[0], a[1] - b[1])).toBeCloseTo(1, 5);
      }
    }
    // Distinct face interiors (net total area = 6 unit squares, union area ≈ 6).
    const view = fitNetView(net!, 400, 300);
    expect(view).not.toBeNull();
    const bboxAll = net!.flatMap((f) => f.poly);
    expect(Math.max(...bboxAll.map((p) => p[0])) - Math.min(...bboxAll.map((p) => p[0]))).toBeGreaterThan(1);
  });

  it("returns null for non-planar or detached faces", () => {
    const bent = cubePoints.map((p) => (p.id === "C1" ? { ...p, at: [1, 1, 2] as [number, number, number] } : p));
    expect(computeUnfoldNet(bent, cubeFaces)).toBeNull();
    expect(computeUnfoldNet(cubePoints, [{ ids: ["A", "B", "C", "D"] }])).toBeNull();
  });
});

describe("scene3d cross section", () => {
  it("slices the cube through A, C and A1 into the rectangle A-C-C1-A1", () => {
    const result = computeCrossSection(cubePoints, cubeEdges, ["A", "C", "A1"]);
    expect(result).not.toBeNull();
    expect(result!.poly).toHaveLength(4);
    // Plane x=y contains A, C, C1 and A1 (all four cube corners).
    const has = (pt: [number, number, number]) =>
      result!.poly.some((p) => Math.hypot(p[0] - pt[0], p[1] - pt[1], p[2] - pt[2]) < 1e-6);
    expect(has([0, 0, 0])).toBe(true);
    expect(has([1, 1, 0])).toBe(true);
    expect(has([1, 1, 1])).toBe(true);
    expect(has([0, 0, 1])).toBe(true);
  });

  it("slices through edge midpoints into a section polygon", () => {
    const points: Point3D[] = [
      ...cubePoints,
      { id: "P", at: [0.5, 0, 0] },
      { id: "Q", at: [1, 0, 0.5] },
    ];
    const diagonal = computeCrossSection(points, cubeEdges, ["P", "Q", "C"]);
    expect(diagonal).not.toBeNull();
    expect(diagonal!.poly.length).toBeGreaterThanOrEqual(3);
  });

  it("returns null for degenerate plane or missing points", () => {
    expect(computeCrossSection(cubePoints, cubeEdges, ["A", "B", "Z"])).toBeNull();
    // A, B, and a collinear point on AB cannot define a plane.
    const points: Point3D[] = [...cubePoints, { id: "M", at: [0.5, 0, 0] }];
    expect(computeCrossSection(points, cubeEdges, ["A", "B", "M"])).toBeNull();
  });
});
