/**
 * 读题上传前的图片尺寸收敛（2026-12-10）。
 *
 * 为什么要有这一层：读题后端实测 2.2 秒读完 9 道题，但用户看到的是 5 秒，
 * 差额全在「把照片从浏览器传到后端」。原实现走原始分辨率 + JPEG 0.92，
 * 手机拍的 A4 试卷约 3000x4000、3MB，base64 编码后再膨胀 33%。
 *
 * 收敛到长边 1600px 后：A4 试卷正文字高约 20-25 像素，视觉模型足够识别；
 * 体积降到 400-600KB，上传时间从 2-3 秒降到 0.5 秒内。
 *
 * 只做等比缩放，不放大——放大只会增加体积，不会增加信息。
 */

/**
 * 上传前的长边上限。
 *
 * 定在 1800 而不是更低：这张图不只用来读整页版式，后续「讲这道题」还会
 * 从原图上裁单题图（约整页的 1/4～1/3 宽度）送给讲解模型。压到 1600 时
 * 裁出来的题图只有 400px 左右，小字会糊。1800 是「上传够快」与「裁图够清」
 * 的折中，比原来的 2200 省三分之一下载量。
 */
export const READ_MAX_EDGE = 1800;

/**
 * JPEG 质量。0.84 是折中：JPEG 对文字的伤害主要在 0.7 以下，0.84 与 0.92
 * 肉眼无差，体积少约三分之一。
 */
export const READ_JPEG_QUALITY = 0.84;

export interface Size {
  width: number;
  height: number;
}

/**
 * 把宽高等比收敛到长边不超过 `maxEdge`。
 *
 * 非法输入（0 / 负数 / NaN）返回 1x1，避免 canvas 拿到 0 尺寸后画不出内容、
 * `toDataURL` 返回 "data:," 这种空串，最终变成一次必然失败的读题请求。
 */
export function fitReadSize(
  width: number,
  height: number,
  maxEdge: number = READ_MAX_EDGE,
): Size {
  const w = Number.isFinite(width) ? Math.floor(width) : 0;
  const h = Number.isFinite(height) ? Math.floor(height) : 0;
  if (w < 1 || h < 1) return { width: 1, height: 1 };

  const longest = Math.max(w, h);
  if (longest <= maxEdge) return { width: w, height: h };

  const scale = maxEdge / longest;
  return {
    width: Math.max(1, Math.round(w * scale)),
    height: Math.max(1, Math.round(h * scale)),
  };
}
