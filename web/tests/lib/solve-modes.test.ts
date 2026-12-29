import assert from "node:assert/strict";
import test from "node:test";

import {
  ALL_SOLVE_MODE_IDS,
  INSTANT_SOLVE_MODES,
  REVIEW_SOLVE_MODES,
  SOLVE_MODES,
  SOLVE_MODE_NOTICES,
  buildSolvePrompt,
} from "../../lib/solve-modes";

const allIds = SOLVE_MODES.map((mode) => mode.id);

/**
 * 2026-12-09 曾把即时入口收成三种（讲这道题/动画解题/先讲思路），理由是不想
 * 在解题门口摆长耗时的按钮。结果同一道题在拍题页三种、在原卷查看器五种，
 * 用户以为「画图讲」「生成视频」被删了。2026-12-10 恢复全量，长耗时提示
 * 交给 SOLVE_MODE_NOTICES 承担，不再靠藏按钮解决。
 *
 * 下面这些断言就是防止再收一次：入口清单一旦少于全量就红。
 */
test("即时解题入口给全量讲法（2026-12-12 下线动画解题后为四种）", () => {
  assert.deepEqual(INSTANT_SOLVE_MODES, allIds);
  for (const id of ["deep_solve", "guided", "visualize", "video_lesson"]) {
    assert.ok(INSTANT_SOLVE_MODES.includes(id as (typeof INSTANT_SOLVE_MODES)[number]),
      `即时入口必须包含 ${id}`);
  }
  // math_animator（动画解题）2026-12-12 起从入口下线；恢复 = 把条目加回 SOLVE_MODES。
  assert.ok(!INSTANT_SOLVE_MODES.includes("math_animator"),
    "动画解题不应出现在即时入口");
});

test("复盘入口与即时入口一致，同一道题任何入口都不少讲法", () => {
  assert.deepEqual(REVIEW_SOLVE_MODES, allIds);
  assert.deepEqual(REVIEW_SOLVE_MODES, INSTANT_SOLVE_MODES);
  assert.deepEqual(ALL_SOLVE_MODE_IDS, allIds);
});

test("入口清单必须是全量讲法，且顺序与 SOLVE_MODES 一致", () => {
  for (const id of [...INSTANT_SOLVE_MODES, ...REVIEW_SOLVE_MODES]) {
    assert.ok(allIds.includes(id), `${id} 必须存在于 SOLVE_MODES`);
  }
  // 顺序由 SOLVE_MODES 决定，避免各入口自己排一套。
  assert.deepEqual([...INSTANT_SOLVE_MODES], allIds);
  assert.deepEqual([...REVIEW_SOLVE_MODES], allIds);
});

test("主按钮「讲这道题」排在第一位，且唯一", () => {
  const primaries = SOLVE_MODES.filter((mode) => mode.primary);
  assert.equal(primaries.length, 1, "只能有一个主按钮");
  assert.equal(primaries[0].id, "deep_solve");
  assert.equal(SOLVE_MODES[0].id, "deep_solve");
});

test("每个讲法都有 label/description，且没有未登记的讲法", () => {
  for (const mode of SOLVE_MODES) {
    assert.ok(mode.label.trim().length > 0, `${mode.id} 缺少 label`);
    assert.ok(mode.description.trim().length > 0, `${mode.id} 缺少 description`);
  }
  assert.equal(SOLVE_MODES.length, 4, "讲法数量变了（2026-12-12 下线动画解题后为四种）：新增/删除讲法要同时改这里和所有入口");
});

test("动画/视频讲法必须带 1-3 分钟的预期提示文案", () => {
  assert.match(SOLVE_MODE_NOTICES.math_animator ?? "", /1-3 分钟/);
  assert.match(SOLVE_MODE_NOTICES.video_lesson ?? "", /1-3 分钟/);
});

test("课件交接文案带「题目：」标记，后端才能剥出纯题面", () => {
  // 2026-12-11：五个入口各自拼自己的指令，后端拿整条消息当题面，
  // 课件标题和同题缓存键里全是"请把这道题做成一段视频…"。
  // 现在统一由 buildSolvePrompt 生成，标记缺了后端就剥不出来。
  const prompt = buildSolvePrompt("video_lesson", { text: "8.已知椭圆 C，求离心率。" });
  assert.match(prompt, /题目：8\.已知椭圆 C，求离心率。$/);
});
