// 解题/画图/动画/视频交接时，模型需要一段带格式要求的提示词，但学生
// 不该在对话里看到它。历史消息有的用“题目：”分隔，有的直接把指令写在
// 第一行（如“请一步一步讲这道题：”），两种都要还原成干净题面。

const PROMPT_FIRST_LINE =
  /^(?:请一步一步讲这道题|请把这道题|请用图示|请用动画|请复盘|请讲这道题|先讲思路)[^\n：:]*(?:[：:]\s*|\n+)/;

/**
 * 英文界面下有的入口直接用英文指令（如错题本「讲给我听」拼的是
 * `t("Explain this problem step by step:")` 而不是走 solve-modes），
 * 中文正则匹配不到，学生气泡就会原样露出这句内部提示词。
 * 只匹配本应用实际会生成的这一句，避免误伤用户自己写的 "Explain ..."。
 */
const PROMPT_FIRST_LINE_EN = /^explain this problem step by step\s*[:：]\s*/i;

import { guidedPrefix } from "./answer-mode";

export function withoutGuidedPrompt(content: string): string {
  const prefix = guidedPrefix() + "\n\n";
  return content.startsWith(prefix) ? content.slice(prefix.length) : content;
}

import { IMAGE_CHECK_SUFFIX } from "./image-check-suffix";

export function visibleQuestionText(content: string): string {
  if (!content) return content;
  content = withoutGuidedPrompt(content);
  const marker = content.lastIndexOf("题目：");
  if (marker >= 0) {
    const question = content.slice(marker + "题目：".length).trim();
    if (question) return marker > 0 && question.endsWith(IMAGE_CHECK_SUFFIX)
      ? question.slice(0, -IMAGE_CHECK_SUFFIX.length).trimEnd() || question
      : question;
  }
  const stripped = content.replace(PROMPT_FIRST_LINE, "").replace(PROMPT_FIRST_LINE_EN, "").trim();
  return stripped || content;
}
