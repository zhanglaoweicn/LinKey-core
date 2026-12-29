/**
 * LinKey 发行版契约（0.3.x）。
 *
 * 上游 DeepTutor 假设产品要支持 12 种界面语言，且所有业务代码都已收敛到
 * 统一架构边界。LinKey 是面向国内 K12 的独立发行版：界面 / 讲解 / 课件 /
 * 配音固定中文，账户模型也已改成「学生专属」。所以验收标准要跟着改：
 *
 *   1. 非交付语言的词典质量不再作为交付条件 —— 用例保留、显式标注跳过，
 *      不是静默删除。将来重新开放多语言时，把 DELIVERED_LOCALES 加回即可，
 *      相关用例自动恢复，不用改测试代码。
 *   2. 继承下来的架构违规不假装为零，而是冻结成基线「棘轮」：只许减少，
 *      不许新增。谁再新写一处就红灯；修好一处就从清单里划掉。
 *
 * 本文件只被 tests/ 下的 node 测试引用，不进前端产物、不影响发布包。
 */
import assert from "node:assert/strict";

export const DELIVERED_LOCALES: readonly string[] = ["zh"];

export function isLocaleDelivered(locale: string): boolean {
  return DELIVERED_LOCALES.includes(locale);
}

/** 给 node:test 的 skip 选项用：已交付返回 false，未交付返回说明文字。 */
export function skipReasonForLocale(locale: string): false | string {
  return isLocaleDelivered(locale)
    ? false
    : `LinKey 只交付中文界面（${DELIVERED_LOCALES.join("、")}），${locale} 词典不参与交付`;
}

/**
 * 以下四份清单是 2026-12-03 全量 node 测试实测的存量违规，冻结于此。
 * 路径均不含行号：源码改行号不应误报，只有「新文件里出现同类写法」才报。
 */
export const STORAGE_BASELINE: readonly string[] = [
  "app/lock/page.tsx",
  "app/parent/page.tsx",
  "app/tutor/canvas/page.tsx",
  "app/tutor/lock/page.tsx",
  "app/tutor/parent/page.tsx",
  "app/tutor/profiles/page.tsx",
  "app/viewer/page.tsx",
  "app/viewer/page.tsx",
  "components/camera/AnswerCameraDialog.tsx",
  "components/chat/home/ChatComposer.tsx",
  "components/sidebar/SidebarShell.tsx",
  "components/tutor/TutorShell.tsx",
  "components/visualize/Scene3DRenderer.tsx",
  "components/visualize/VisualizationViewer.tsx",
  "features/chat/messages/AnswerFeedback.tsx",
  "features/chat/messages/ChatMessageList.tsx",
  "lib/answer-mode.ts",
  "lib/ask-question.ts",
  "lib/camera.ts",
  "lib/seed-log.ts",
  "lib/session-role.ts",
  "lib/task-table.ts",
  "lib/tutor-profile-api.ts",
  "lib/visualize-types.ts",
];

export const FETCH_BASELINE: readonly string[] = [
  "app/(workspace)/courseware/page.tsx",
  "app/(workspace)/papers/page.tsx",
  "app/lock/page.tsx",
  "app/parent/page.tsx",
  "app/tutor/canvas/page.tsx",
  "app/tutor/courseware/page.tsx",
  "app/tutor/courseware/player/page.tsx",
  "app/tutor/lock/page.tsx",
  "app/tutor/mistakes/page.tsx",
  "app/tutor/parent/page.tsx",
  "app/tutor/settings/page.tsx",
  "app/tutor/training/page.tsx",
  "components/chat/home/PaperViewerTabBody.tsx",
  "components/tutor/TutorQuickSetup.tsx",
  "lib/checkin-api.ts",
];

export const TITLE_BASELINE: readonly string[] = [
  "app/(workspace)/papers/page.tsx",
  "app/tutor/canvas/page.tsx",
  "app/tutor/courseware/player/page.tsx",
  "app/tutor/history/page.tsx",
  "app/tutor/mistakes/page.tsx",
  "app/tutor/page.tsx",
  "app/tutor/papers/page.tsx",
  "app/tutor/training/page.tsx",
  "components/chat/home/ChatComposer.tsx",
  "components/chat/home/PageProblemsPanel.tsx",
  "components/chat/home/PaperViewerTabBody.tsx",
  "components/common/AnswerStepRail.tsx",
  "components/tutor/TutorShell.tsx",
];

export const ZH_EN_LITERAL_BASELINE: readonly string[] = [
  "app/(workspace)/homework/page.tsx",
  "app/(workspace)/today/page.tsx",
  "app/lock/page.tsx",
  "app/tutor/canvas/page.tsx",
  "app/tutor/lock/page.tsx",
  "components/camera/AnswerCameraDialog.tsx",
  "components/camera/CameraCaptureModal.tsx",
];

/**
 * 棘轮断言：实际违规必须是基线的子集（只许变少，不许变多）。
 * actual 与 baseline 都应传「文件路径」，不含行号。
 */
export function assertNoNewViolations(
  actual: readonly string[],
  baseline: readonly string[],
  label: string,
): void {
  const known = new Set(baseline);
  const added = [...new Set(actual)].filter((file) => !known.has(file)).sort();
  assert.deepEqual(
    added,
    [],
    `${label}：出现基线之外的新违规（棘轮只许减少不许新增）:\n${added.join("\n")}\n` +
      "若这些写法已按规范修好，请从 release-contract.ts 的基线里删掉对应文件。",
  );
}
