/**
 * LinkTutor 展示格式工具（2026-12-02 去重）。
 *
 * `fmtDate()` 曾有 4 份实现、三种不同粒度（纯数字简写 / 短月份 / 带时分），
 * `kpText()` 曾在 canvas/paper 各一份。这里按语义收敛成具名样式，避免
 * 同一产品里日期格式与知识点取值的分叉。
 */

/** 日期展示样式，对应原来 4 处调用的三种语义。 */
export type TutorDateStyle =
  /** 12/2 —— 首页、励志页的时间戳 */
  | "numeric"
  /** 12月2日 / Dec 2 —— 错题本列表 */
  | "short"
  /** 12/2 14:30 —— 试题集列表 */
  | "datetime"
  /** 2026/12/2 —— 课件卡片（含年份，等同 toLocaleDateString() 的默认输出） */
  | "full";

const DATE_STYLE_OPTIONS: Record<TutorDateStyle, Intl.DateTimeFormatOptions> = {
  numeric: { month: "numeric", day: "numeric" },
  short: { month: "short", day: "numeric" },
  datetime: { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" },
  full: { year: "numeric", month: "numeric", day: "numeric" },
};

/**
 * 秒级时间戳 → 本地化日期文本。
 * locale 默认 undefined（跟随浏览器，保持既有行为）；第三批 i18n 接入时
 * 由调用方传入 i18n.language 即可统一多语言。
 */
export function fmtDate(ts?: number, style: TutorDateStyle = "numeric", locale?: string): string {
  if (!ts) return "";
  try {
    return new Date(ts * 1000).toLocaleDateString(locale, DATE_STYLE_OPTIONS[style]);
  } catch {
    return "";
  }
}

/** 知识点标签可能返回对象（{kp_id, structure_id, label}）或字符串 —— 统一取首个字符串。 */
export interface KpTag {
  label?: string;
  kp_id?: string;
  structure_id?: string;
}

export function kpText(tags?: Array<string | KpTag>): string {
  const first = tags?.[0];
  if (!first) return "";
  return typeof first === "string"
    ? first
    : first.label || first.kp_id || first.structure_id || "";
}

const SUBJECT_CN: Record<string, string> = {
  math: "数学",
  physics: "物理",
  chemistry: "化学",
  biology: "生物",
  chinese: "语文",
  english: "英语",
};

const BAND_CN: Record<string, string> = {
  primary_low: "小学低年级",
  primary_high: "小学",
  junior: "初中",
  senior_high: "高中",
};

/** 学科短标签；未知返回空串（列表里宁可不显示，也不写 other）。 */
export function subjectCn(subject?: string | null): string {
  return SUBJECT_CN[String(subject || "").toLowerCase()] || "";
}

/** 学段短标签；未知返回空串。 */
export function bandCn(band?: string | null): string {
  return BAND_CN[String(band || "").toLowerCase()] || "";
}
