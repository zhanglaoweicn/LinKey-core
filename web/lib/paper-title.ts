/** 试题标题清洗（2026-11-17）。
 *
 * 自动命名直接截取读题首行时，会把原始 LaTeX（`$\sqrt{27}...`）和未闭合的
 * `$` 带进标题，列表里显示成乱码。展示与落名统一走这里：
 * 去掉公式段、残留命令符、尾部标点，限长。
 */
export function cleanPaperTitle(raw?: string | null): string {
  if (!raw) return "";
  let s = String(raw);
  // 卷头说明不是标题：OCR 常把“本试卷共 8 页，满分 100 分，考试时长…”
  // 拼在标题后面。截到说明词之前，标题只留“学年 + 考试名 + 学科”。
  s = s.split(/本试卷|本卷|满分|考试时长|考试时间|考生务必|考试结束|时间\s*[:：]|班级\s*[:：]|姓名\s*[:：]|学号\s*[:：]/)[0];
  // 完整行内/块公式先去掉
  s = s.replace(/\$\$[^$]*\$\$/g, " ");
  s = s.replace(/\$[^$]*\$/g, " ");
  // 未闭合的 $ 之后一律截断（多半是截断的公式开头）
  const dollar = s.indexOf("$");
  if (dollar >= 0) s = s.slice(0, dollar);
  // LaTeX 命令与残留符号
  s = s.replace(/\\[a-zA-Z]+/g, " ");
  s = s.replace(/[{}_^\\]/g, " ");
  // 压缩空白与尾部标点
  s = s.replace(/\s+/g, " ").replace(/[\s·\-—:：,，.。]+$/g, "").trim();
  return s.slice(0, 60);
}
