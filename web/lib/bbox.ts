/**
 * 题框坐标统一工具（2026-12-09 从 canvas / PastedImageSolveDialog / ProblemThumb
 * 三份同源实现收拢）。
 *
 * bbox 有两种合法形态：
 * - 0–1000 栅格（grid anchoring / split_page 精修写入的值）
 * - 0–1 归一化（读题模型 / OCR 通道的值）
 *
 * 模型偶发在**同一个数组里混用两种单位**（真机 2026-12-09：[0, 0.728, 1000, 0.272]
 * —— x/w 是栅格、y/h 是归一化）。整组判单位会把 0.728 当成栅格里的 0.07%，
 * 框直接退化画不出来（画布显示"没识别到"）。所以按**分量**判：每个值独立
 * 判断 >1.5 则视为栅格值除以 1000。纯栅格、纯归一化、混合三种输入都收敛到
 * 同一参照系。
 */

import type { CSSProperties } from "react";

const GRID = 1000;

/** 判定"这是栅格值而不是归一化小数"的阈值。取 1.5 容忍 1.02 这类轻微越界。 */
const GRID_THRESHOLD = 1.5;

/** bbox（0–1000 栅格 / 0–1 归一化 / 二者混合）→ 统一到 0–1000 并裁进页面。 */
export function bbox1000(bbox?: number[] | null): [number, number, number, number] | null {
  if (!Array.isArray(bbox) || bbox.length !== 4 || bbox.some(v => v == null)) return null;
  const nums = bbox.map((v) => Number(v));
  if (!nums.every(Number.isFinite)) return null;
  const [x, y, w, h] = nums.map((v, i) => {
    // Grid origin 1 is one tick when that axis has a grid-sized span.
    if (i < 2 && Math.abs(v) === 1 && nums[i + 2] > GRID_THRESHOLD) return v;
    return Math.abs(v) <= GRID_THRESHOLD ? v * GRID : v;
  });
  const left = Math.max(0, Math.min(GRID, x));
  const top = Math.max(0, Math.min(GRID, y));
  const width = Math.min(GRID, x + w) - left;
  const height = Math.min(GRID, y + h) - top;
  if (width <= 2 || height <= 2) return null;
  return [left, top, width, height];
}

/** bbox → 原图百分比定位（0–1000 栅格 → CSS 百分比）。 */
export function bboxStyle(bbox?: number[] | null): CSSProperties | null {
  const v = bbox1000(bbox);
  if (!v) return null;
  return {
    left: `${v[0] / 10}%`,
    top: `${v[1] / 10}%`,
    width: `${v[2] / 10}%`,
    height: `${v[3] / 10}%`,
  };
}
