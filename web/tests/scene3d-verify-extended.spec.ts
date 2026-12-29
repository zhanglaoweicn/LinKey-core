import { describe, expect, it } from "vitest";
import { coerceScene3DSpec, verifyScene3D } from "@/components/visualize/Scene3DRenderer";

function specWith(checks: unknown[]) {
  const spec = coerceScene3DSpec({
    kind: "scene3d",
    points: [
      { id: "A", at: [0, 0, 0] },
      { id: "B", at: [1, 0, 0] },
      { id: "C", at: [1, 1, 0] },
      { id: "D", at: [0, 1, 0] },
      { id: "E", at: [0, 0, 1] },
      { id: "M", at: [0.5, 0, 0] },
      { id: "Q", at: [0.25, 0, 0] },
    ],
    edges: [
      { from: "A", to: "B" },
      { from: "B", to: "C" },
      { from: "C", to: "D" },
      { from: "D", to: "A" },
      { from: "A", to: "E" },
    ],
    faces: [
      { ids: ["A", "B", "C"] },
      { ids: ["A", "C", "D"] },
      { ids: ["A", "B", "E"] },
    ],
    checks,
  });
  expect(spec).not.toBeNull();
  return spec!;
}

describe("verifyScene3D extended checks", () => {
  it("accepts parallel / perpendicular / coplanar / midpoint / on_segment", () => {
    const report = verifyScene3D(
      specWith([
        { kind: "parallel", a: ["A", "B"], b: ["D", "C"] },
        { kind: "perpendicular", a: ["A", "B"], b: ["A", "D"] },
        { kind: "coplanar", points: ["A", "B", "C", "D"] },
        { kind: "midpoint", point: "M", edge: ["A", "B"] },
        { kind: "on_segment", point: "Q", edge: ["A", "B"], ratio: 0.25 },
      ]),
    );
    expect(report.failed).toBe(0);
    expect(report.passed).toBe(5);
  });

  it("rejects wrong relationships", () => {
    const report = verifyScene3D(
      specWith([
        { kind: "parallel", a: ["A", "B"], b: ["B", "C"] },
        { kind: "perpendicular", a: ["A", "B"], b: ["A", "C"] },
        { kind: "coplanar", points: ["A", "B", "C", "E"] },
        { kind: "midpoint", point: "Q", edge: ["A", "B"] },
        { kind: "on_segment", point: "E", edge: ["A", "B"], ratio: 0.5 },
      ]),
    );
    expect(report.passed).toBe(0);
    expect(report.failed).toBe(5);
  });

  it("preserves crossSection through coercion", () => {
    const spec = coerceScene3DSpec({
      ...specWith([]),
      crossSection: { plane: ["A", "B", "C"], label: "截面" },
    });
    expect(spec?.crossSection).toEqual({ plane: ["A", "B", "C"], label: "截面" });
  });
});
