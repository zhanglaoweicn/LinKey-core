import assert from "node:assert/strict";
import test from "node:test";

import { READ_JPEG_QUALITY, READ_MAX_EDGE, fitReadSize } from "../lib/image-fit";

/**
 * 读题上传前的尺寸收敛（2026-12-10）。
 *
 * 实测：整页读题后端只要 2.2 秒（9 题），但前端计时显示 5 秒——差额在
 * 图片上传。原实现是原始分辨率 + JPEG 0.92，手机拍的试卷约 3000x4000、
 * 3MB，base64 后再膨胀 33%，传到后端要 2-3 秒。
 *
 * 收敛到长边 1600px / 质量 0.82 后体积约 400-600KB，上传降到 0.5 秒内。
 * A4 试卷在 1600px 下正文字高约 20-25 像素，视觉模型识别足够。
 *
 * 这条测试锁住三件事：长边不超过上限、比例不变、小图不放大。
 */

test("长边超限时等比缩到上限", () => {
  // 竖拍手机照片：3000x4000
  assert.deepEqual(fitReadSize(3000, 4000), { width: 1350, height: 1800 });
  // 横拍：4000x3000
  assert.deepEqual(fitReadSize(4000, 3000), { width: 1800, height: 1350 });
});

test("小图不放大", () => {
  // 放大只会增加传输体积且不增加信息
  assert.deepEqual(fitReadSize(800, 600), { width: 800, height: 600 });
  assert.deepEqual(fitReadSize(1800, 1200), { width: 1800, height: 1200 });
});

test("恰好等于上限时保持不变", () => {
  assert.deepEqual(fitReadSize(1800, 1800), { width: 1800, height: 1800 });
  assert.deepEqual(fitReadSize(1200, 1800), { width: 1200, height: 1800 });
});

test("极窄长图按长边收敛且不出现 0 宽高", () => {
  const thin = fitReadSize(200, 5000);
  assert.equal(thin.height, 1800);
  assert.ok(thin.width >= 1, "宽度不能取整成 0，canvas 会画不出来");
});

test("非法尺寸返回最小值而不是 NaN", () => {
  for (const [w, h] of [
    [0, 0],
    [-100, 400],
    [Number.NaN, 400],
  ] as const) {
    const out = fitReadSize(w, h);
    assert.ok(Number.isFinite(out.width) && out.width >= 1, `width=${out.width}`);
    assert.ok(Number.isFinite(out.height) && out.height >= 1, `height=${out.height}`);
  }
});

test("压缩常量在合理区间", () => {
  assert.equal(READ_MAX_EDGE, 1800);
  assert.ok(READ_JPEG_QUALITY >= 0.78 && READ_JPEG_QUALITY <= 0.9, "质量过低会糊掉小字");
});
