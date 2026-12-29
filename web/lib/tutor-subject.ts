/**
 * LinkTutor 学科与色调共用表（2026-12-02 去重）。
 *
 * 背景：`subjectTone()` 曾在 page/mistakes/papers/courseware 各存一份，
 * `PROFILE_COLORS` 在 TutorShell/parent 各存一份，`SUBJECT_COLORS` 在
 * courseware 单独一份 —— 同一套色值散落 4 处，改一处就分叉。统一放这里。
 */

export type ToneName =
  | "coral"
  | "teal"
  | "indigo"
  | "amber"
  | "rose"
  | "sky"
  | "lime"
  | "green"
  | "neutral";

/** 色调 → 十六进制。学习档案头像色、学科色块都取自此表。 */
export const TONE_HEX: Record<ToneName, string> = {
  coral: "#e15b38",
  teal: "#2f8a77",
  indigo: "#5b6ee1",
  amber: "#dd9a2e",
  rose: "#d95f83",
  sky: "#3d8fbf",
  lime: "#6d9634",
  green: "#4f8f4a",
  neutral: "#a99b88",
};

/** 学习档案头像可选色板（沿用旧 PROFILE_COLORS 的键集合，值同 TONE_HEX）。 */
export const PROFILE_COLORS: Record<string, string> = {
  coral: TONE_HEX.coral,
  teal: TONE_HEX.teal,
  indigo: TONE_HEX.indigo,
  amber: TONE_HEX.amber,
  rose: TONE_HEX.rose,
  sky: TONE_HEX.sky,
  lime: TONE_HEX.lime,
  green: TONE_HEX.green,
};

const SUBJECT_TONE: Record<string, ToneName> = {
  math: "coral",
  physics: "indigo",
  chemistry: "teal",
  biology: "lime",
  geography: "sky",
  chinese: "rose",
  english: "amber",
};

/** 学科 → 色调名（用于 lt-tone-* / data-tone）。未知学科返回 neutral。 */
export function subjectTone(subject?: string): ToneName {
  return (subject && SUBJECT_TONE[subject]) || "neutral";
}

/** 学科 → 十六进制色（courseware 的学科色块用）。 */
export function subjectColor(subject?: string): string {
  return TONE_HEX[subjectTone(subject)];
}

/**
 * 学科下拉的标准清单：[value, i18n key]。
 * 原 mistakes 的 MANUAL_SUBJECTS 缺「地理」，与 courseware 的 SUBJECTS 不一致；
 * 这里取并集，让手动录入错题也能归到地理（subjectTone 早已支持 geography）。
 *
 * 2026-12-02：第二列由中文改为 i18n key（key 即英文源文案，见 i18n/init.ts 的
 * keySeparator:false 约定）。渲染时需 `t(key)`；这样切换语言时学科名跟着变，
 * 不必为 8 个学科另建一套映射。
 */
export const TUTOR_SUBJECTS: Array<[string, string]> = [
  ["math", "Math"],
  ["physics", "Physics"],
  ["chemistry", "Chemistry"],
  ["biology", "Biology"],
  ["geography", "Geography"],
  ["chinese", "Chinese language"],
  ["english", "English"],
  ["other", "Other subject"],
];

/** 学科 → i18n key。未知/空返回 other 的 key。 */
export function subjectKey(subject?: string): string {
  return TUTOR_SUBJECTS.find(([id]) => id === (subject || "other"))?.[1] || "Other subject";
}

/**
 * 学科 → 当前语言下的名称。
 * 显式要求传入 `t`，避免漏改的调用点静默返回英文 key（tsc 会直接报错）。
 */
export function subjectLabel(
  subject: string | undefined,
  t: (key: string) => string,
): string {
  return t(subjectKey(subject));
}
