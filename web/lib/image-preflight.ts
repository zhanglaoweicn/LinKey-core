/**
 * 本地拍照质量预检（与后端 homework_reader/image_preflight.py 同口径）。
 *
 * 快门后立刻在浏览器算清晰度/亮度/空白/分辨率，给出重拍建议，
 * 不让糊图、黑图、空白纸去浪费一次 OCR/读题调用。失败永不阻断流程。
 */

export interface ImagePreflight {
  ok: boolean;
  width: number;
  height: number;
  brightness: number;
  contrast: number;
  laplacianVariance: number;
  sharpness: number;
  uniform: boolean;
  tooDark: boolean;
  tooSmall: boolean;
  blurry: boolean;
  usable: boolean;
  issues: string[];
  suggestion: string;
  error?: string;
}

const METRIC_MAX_SIDE = 512;
const MIN_EDGE_PX = 480;
const DARK_MEAN = 28;
const UNIFORM_STD = 2;
const SHARPNESS_BLUR = 0.25;

const SUGGESTIONS: Record<string, string> = {
  too_small: "照片分辨率偏低，请靠近题目或重拍高清照片。",
  too_dark: "画面偏暗，建议补光或开闪光灯后重拍。",
  uniform: "画面几乎是空白的，请对准题目内容再拍。",
  blurry: "这张有点糊，建议保持镜头稳定后重拍。",
};

function fail(error: string, width = 0, height = 0): ImagePreflight {
  return {
    ok: false,
    width,
    height,
    brightness: 0,
    contrast: 0,
    laplacianVariance: 0,
    sharpness: 0,
    uniform: false,
    tooDark: false,
    tooSmall: false,
    blurry: false,
    usable: false,
    issues: [],
    suggestion: "",
    error,
  };
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("image load failed"));
    img.src = src;
  });
}

export async function preflightImage(src: string): Promise<ImagePreflight> {
  if (!src) return fail("empty image");
  try {
    const img = await loadImage(src);
    const width = img.naturalWidth || img.width;
    const height = img.naturalHeight || img.height;
    if (!width || !height) return fail("invalid image dimensions");
    const scale = Math.min(1, METRIC_MAX_SIDE / Math.max(width, height));
    const w = Math.max(4, Math.round(width * scale));
    const h = Math.max(4, Math.round(height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return fail("canvas unavailable", width, height);
    ctx.drawImage(img, 0, 0, w, h);
    const { data } = ctx.getImageData(0, 0, w, h);
    const gray = new Float64Array(w * h);
    let sum = 0;
    for (let i = 0, j = 0; i < data.length; i += 4, j += 1) {
      const v = data[i] * 0.299 + data[i + 1] * 0.587 + data[i + 2] * 0.114;
      gray[j] = v;
      sum += v;
    }
    const brightness = sum / (w * h);
    let varSum = 0;
    for (let i = 0; i < gray.length; i += 1) {
      const d = gray[i] - brightness;
      varSum += d * d;
    }
    const contrast = Math.sqrt(varSum / (w * h));
    let lapSum = 0;
    let lapSq = 0;
    let count = 0;
    for (let y = 1; y < h - 1; y += 1) {
      for (let x = 1; x < w - 1; x += 1) {
        const idx = y * w + x;
        const lap =
          -4 * gray[idx] + gray[idx - 1] + gray[idx + 1] + gray[idx - w] + gray[idx + w];
        lapSum += lap;
        lapSq += lap * lap;
        count += 1;
      }
    }
    const lapMean = count ? lapSum / count : 0;
    const laplacianVariance = count ? Math.max(0, lapSq / count - lapMean * lapMean) : 0;
    const sharpness =
      laplacianVariance > 0 ? laplacianVariance / (120 + laplacianVariance) : 0;
    const uniform = contrast < UNIFORM_STD;
    const tooDark = brightness < DARK_MEAN || (brightness < 40 && contrast < 6);
    const tooSmall = Math.min(width, height) < MIN_EDGE_PX;
    const blurry = !uniform && sharpness < SHARPNESS_BLUR;
    const issues: string[] = [];
    if (tooSmall) issues.push("too_small");
    if (tooDark) issues.push("too_dark");
    if (uniform) issues.push("uniform");
    if (blurry) issues.push("blurry");
    return {
      ok: true,
      width,
      height,
      brightness: Number(brightness.toFixed(2)),
      contrast: Number(contrast.toFixed(2)),
      laplacianVariance: Number(laplacianVariance.toFixed(2)),
      sharpness: Number(sharpness.toFixed(4)),
      uniform,
      tooDark,
      tooSmall,
      blurry,
      usable: !(tooSmall || tooDark || uniform),
      issues,
      suggestion: issues.slice(0, 2).map((key) => SUGGESTIONS[key] || "").filter(Boolean).join("；"),
    };
  } catch (err) {
    return fail(err instanceof Error ? err.message : "preflight failed");
  }
}

export function preflightHint(report: ImagePreflight): string {
  // 模糊已经由连拍选帧的 shotHint 单独提示；这里只报暗/空白/太小等其它问题。
  if (!report.ok) return "";
  const other = report.issues.filter((key) => key !== "blurry");
  if (!other.length) return "";
  return report.suggestion || SUGGESTIONS[other[0]] || "";
}
