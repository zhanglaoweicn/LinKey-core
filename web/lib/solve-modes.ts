import {getActiveChildId} from "@/lib/tutor-profile-api";
/**
 * 全应用统一的“解题方式”（2026-12-07）。
 *
 * 之前画布、粘贴图片弹窗、题目列表、相机读题各自写一套按钮和提示词：
 * 画布有 5 种、题目列表只有 3 种、相机又是另一套。用户在同一道题上
 * 看到的入口不一致，也不知道少掉的方式去哪了。
 *
 * 这个模块把“有哪些方式、每种方式的提示词、如何交接给聊天”收成一份，
 * UI 只负责渲染。新增/调整方式只改这里。
 */

import { setAnswerMode } from "@/lib/answer-mode";
import { problemKey, startHintMode, stopHintMode } from "@/lib/ask-question";
import { setActivePaper, setPendingPromptPayload } from "@/lib/pending-prompt";
import { browserStorage } from "@/shared/storage";

const SOLVE_NOTICE_KEY = "linkey.solve-notice";

/** 跨路由/整页重载的“预计耗时”提示；由聊天页挂载后消费一次。 */
export function consumeSolveNotice(): string | null {
  const message = browserStorage.readRaw("session", SOLVE_NOTICE_KEY);
  if (message) browserStorage.removeRaw("session", SOLVE_NOTICE_KEY);
  return message;
}

export type SolveModeId =
  | "deep_solve"
  | "guided"
  | "math_animator"
  | "visualize"
  | "video_lesson";

export interface SolveModeMeta {
  id: SolveModeId;
  label: string;
  description: string;
  /** 主按钮：放在最上面、整行；其余进 2 列网格。 */
  primary?: boolean;
}

export const SOLVE_MODES: SolveModeMeta[] = [
  { id: "deep_solve", label: "对话解题", description: "完整讲解，不跳步", primary: true },
  { id: "guided", label: "先讲思路", description: "答案留给你" },
  // 2026-12-12 产品决策：动画解题（math_animator）从全站入口下线。
  // 实测多次超时失败（12-07 两题超 5 分钟、12-08 物理题 4 分钟硬超时），
  // 其「动态演示」表达力已被视频课件（video_lesson，Remotion 多场景+语音）
  // 覆盖；静态图需求由画图讲承担。类型联合、SOLVE_MODE_NOTICES 与
  // buildSolvePrompt 的 case 保留：历史会话消息渲染与防御性兜底仍需要。
  // 恢复方式：把条目加回本数组即可，全应用入口随之恢复。
  { id: "visualize", label: "画图解题", description: "图示 / 可视化" },
  { id: "video_lesson", label: "视频解题", description: "分步讲解（1-3 分钟）" },
];

export const SOLVE_PRIMARY = SOLVE_MODES.find((mode) => mode.primary) ?? SOLVE_MODES[0];
export const SOLVE_SECONDARY = SOLVE_MODES.filter((mode) => !mode.primary);

/**
 * 讲法清单：一处定义，所有入口共用（2026-12-10 恢复完整五种）。
 *
 * 2026-12-09 曾把即时解题入口收成三种（讲这道题 / 动画解题 / 先讲思路），
 * 理由是「画图讲与动画重复」「生成视频要等 1-3 分钟，不该摆在解题门口」。
 * 但实际后果是：同一道题在拍题结果页只能看到三种，在原卷查看器里却能看到
 * 五种——用户以为功能被删了，而且要从拍题页换一种讲法就得退回原卷重找。
 *
 * 现在统一为 SOLVE_MODES 的全量，顺序也由它决定，新增讲法只改一处。
 * 长耗时讲法的预计耗时提示由 SOLVE_MODE_NOTICES 承担，不靠藏起按钮解决。
 */
export const ALL_SOLVE_MODE_IDS: SolveModeId[] = SOLVE_MODES.map(
  (mode) => mode.id,
);

/** 即时解题入口（拍题 / 画布 / 粘贴图片）。 */
export const INSTANT_SOLVE_MODES: SolveModeId[] = ALL_SOLVE_MODE_IDS;

/** 复盘入口（错题本 / 薄弱点提升）。与即时入口保持一致，避免同一道题少讲法。 */
export const REVIEW_SOLVE_MODES: SolveModeId[] = ALL_SOLVE_MODE_IDS;

export interface SolveHandoffBase {
  /** 题面文字（可以是不完整的 OCR；题图会一起交接）。 */
  text: string;
  imageDataUrl?: string;
  checkImage?: boolean;
  paperSessionId?: string;
  /** 错题复盘：带“我当时写的/老师批注”。 */
  reviewMode?: boolean;
  answerText?: string;
  teacherComment?: string;
  /** 已知的学科/学段（如有）：随 turn config 交给后端做学科 × 学段策略。 */
  subject?: string;
  gradeBand?: string;
}

export interface SolveHandoffInput extends SolveHandoffBase {
  mode: SolveModeId;
}

/**
 * 各讲法交接前的“预计耗时”提示文案（2026-12-09）。
 *
 * startSolveInChat 跳聊天前写进 sessionStorage；相机弹窗这类不走
 * startSolveInChat 的入口（onExplain 直接交回宿主）也用同一份文案
 * notify，保证全应用对“动画/视频要等 1-3 分钟”的说法只有一种。
 */
export const SOLVE_MODE_NOTICES: Partial<Record<SolveModeId, string>> = {
  math_animator: "动画生成通常需要 1-3 分钟，可随时点停止；太久没出来可以改用“画图解题”。",
  video_lesson: "视频解题通常需要 1-3 分钟，可随时点停止。",
};

function reviewPrompt(input: SolveHandoffBase): string {
  return [
    "请复盘这道考试错题，按顺序回答：",
    "1）我可能错在哪（结合老师批注和我的作答）；",
    "2）正确的思路与关键步骤；",
    "3）涉及的知识点/方法；",
    "4）最后再给答案。",
    "",
    `题目：${input.text}`,
    input.answerText ? `我当时写的：${input.answerText}` : "",
    input.teacherComment ? `老师批注：${input.teacherComment}` : "",
  ]
    .filter(Boolean)
    .join("\n");
}

/** 同一种解题方式在全应用使用同一份提示词。 */
export function buildSolvePrompt(mode: SolveModeId, input: SolveHandoffBase): string {
  const raw = input.text.trim();
  // 短公式也可能是完整题干，仅在没有文字时用题图占位。
  const text = raw || (input.imageDataUrl ? "（题干见附图）" : "");
  const base = (input.reviewMode ? reviewPrompt(input) : text) + (input.imageDataUrl
    ? IMAGE_CHECK_SUFFIX
    : "");
  switch (mode) {
    case "guided":
      return [
        "先讲思路，不给答案：",
        "1. 第一行固定写 **答案：____**",
        "2. 然后 3-5 步，只讲“怎么想”：每步写清看什么条件、用什么方法、检查哪一点。",
        "3. 正文里不许出现最终结果，也不许出现它的具体内容（最终是哪种物质、哪个数值、哪一项），不许写“所以就是 X”。",
        "4. 选择题请学生对照选项；其他题最后留一个可以独立完成的小步骤。",
        "",
        `题目：${base}`,
      ].join("\n");
    case "math_animator":
      return `请用动画把这道题讲清楚：把关键变化动起来，一步一步演示，最后给答案。\n\n题目：${base}`;
    case "visualize":
      return `请用图示/动画讲清楚这道题：先拆条件，再画图或动态演示关键变化，最后给答案。每一步只突出正在使用的量，讲解沿用图中标签，数值变化时同步更新标注。\n读图要求：图/表里的数据要逐行照抄，不得改写日期或数值；地图题先逐一写出每个编号的方位（东/西/南/北、经纬度、临海/内陆），再和题干条件对应，不要凭“最北/最南”直接选编号；看不清或无法确定的地方要明说，不要编造。\n角度与介质：物理图先确认每个角是相对法线、界面还是轴线，按图中标注所在区域使用，不要擅自改成余角；题干只说“外层折射率较玻璃小”时，不要擅自标成空气或 n=1，介质名称和折射率必须与题干一致。\n几何比例：先核对实际端点、点的顺序和等分数，再标出各段长度之比。用总长度回代检查，图示、正文与公式保持一致。\n\n题目：${base}`;
    case "video_lesson":
      return `请把这道题做成一段简短讲解视频/课件：先提示思路，再分步讲解，最后回到原题检验结论。若附题图，请保留原图中的数值、位置关系和单位，缺失条件不要猜测。\n\n题目：${base}`;
    case "deep_solve":
    default:
      return `请一步一步讲这道题：\n读图要求：若题中有图，先用一句话说明图中关键角、线段和介质的定义（尤其角是与法线、界面还是轴线的夹角），全篇按同一套定义推导，不要中途改成余角；几何关系写完后用选项或常识回代检查。\n题目：${base}`;
  }
}

/** 当前模式下聊天输入区应处于哪种学习模式。 */
export function applySolveMode(mode: SolveModeId, text: string): void {
  if (mode === "guided") {
    startHintMode(problemKey(text));
    return;
  }
  // 非“先讲思路”必须彻底退出提示模式。只 setAnswerMode("fast") 不够：
  // ChatComposer 的“过程模式”横幅读的是 hintMode / hintSessions，上一轮
  // 留在 draft（或当前会话）里的提示状态会让新题继续“答案留给你”。
  if (typeof window !== "undefined") {
    const sid = window.location.pathname.match(/\/tutor\/chat\/([^/?#]+)/)?.[1];
    if (sid) stopHintMode(decodeURIComponent(sid));
    stopHintMode("draft");
    stopHintMode();
  }
  setAnswerMode("fast");
}

/**
 * 把一道题按指定方式交接给 /tutor/chat。
 *
 * navigate 由调用方提供：粘贴弹窗在聊天页内需要整页重挂载，其它入口走
 * router.push；交接逻辑只负责 payload 和模式。
 */
export function needsOriginalFigure(input: Pick<SolveHandoffBase,"text"|"imageDataUrl">) {
  return !input.imageDataUrl && /如图所示|如[下右左]图|根据下图|图中所示|观察下图|如图[，,。]/.test(input.text);
}

export function startSolveInChat(
  input: SolveHandoffInput,
  navigate: (href: string) => void,
): false | void {
  const capability = input.mode === "guided" ? "deep_solve" : input.mode;
  const stored=setPendingPromptPayload({
    solveOwner:getActiveChildId(),createdAt:Date.now(),
    text: buildSolvePrompt(input.mode, input),
    capability,
    paperSessionId: input.paperSessionId,
    autoConfig: capability === "visualize",
    hintTopic: input.mode === "guided" ? input.text : undefined,
    // 题目和题图已经在手：不挂联网/执行工具，避免“查公开解析/跑代码”
    // 把一轮拖到几分钟。画布/粘贴弹窗此前已经这么做，现在统一。
    tools: [],
    imageDataUrl: input.imageDataUrl,
    ...(input.checkImage || needsOriginalFigure(input) ? { autoSend: false, checkImage: true } : {}),
    subject: input.subject,
    gradeBand: input.gradeBand,
  });
  if(stored===false)return false;
  applySolveMode(input.mode, input.text);
  if (input.paperSessionId) setActivePaper(input.paperSessionId);
  let notice = SOLVE_MODE_NOTICES[input.mode] ?? "";
  if (notice && typeof window !== "undefined") {
    // 粘贴弹窗会整页重载，直接 notify 会在页面卸载时丢掉；存到 sessionStorage，
    // 由聊天页挂载后弹出。
    browserStorage.writeRaw("session", SOLVE_NOTICE_KEY, notice);
  }
  navigate("/tutor/chat");
}

import { IMAGE_CHECK_SUFFIX } from "./image-check-suffix";
export { IMAGE_CHECK_SUFFIX };
