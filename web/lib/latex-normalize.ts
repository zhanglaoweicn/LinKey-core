/**
 * Turn the maths an LLM actually writes into the maths remark-math can parse.
 *
 * Nothing in the product tells a model which delimiters to use, so one answer
 * arrives as `$x$`, the next as `\(x\)`, the next with the formula in a code
 * span, and the next with no delimiters at all. remark-math only understands
 * `$...$` and `$$...$$`, so everything else reached the reader as raw source —
 * "the LaTeX didn't render". At the same time remark-math's `$` rule is loose
 * enough to swallow prose ("$5 and $10" renders as one formula, both dollar
 * signs gone), which is the same bug seen from the other side — "the $$ got
 * eaten".
 *
 * This module is the single place that reconciles the two. It runs before the
 * markdown parser and leaves behind only `$...$` / `$$...$$` spans remark-math
 * will read the way the writer meant, with every other `$` escaped so it stays
 * a dollar sign.
 *
 * Everything here is deliberately conservative: code blocks and code spans are
 * masked before any rewrite, a bare fragment is only wrapped when every
 * backslash token in it is a control sequence KaTeX knows, and an ambiguous
 * `$` is left as text rather than guessed into a formula.
 */

import { isKnownLatexCommand, isMathTriggerCommand } from "./latex-commands";

const FENCE_LINE_RE = /^ {0,3}(`{3,}|~{3,})(.*)$/;
const INLINE_CODE_SPAN_RE = /(`+)([^`\n]+?)\1/g;
// `$$...$$` first so a display span is never split into two inline ones.
// 被转义的美元号（`\$`，由 escapeStrayDollars 写出）是字面文本，不是定界符。
// 没有这个后行断言，上一趟转义过的公式体又会在下一趟被当成数学读回来，
// 切成新的、非法的跨度。
const MATH_SPAN_RE =
  /(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$|(?<!\\)\$(?!\s)(?:\\.|[^$\n])*?(?<!\s)(?<!\\)\$/g;
const CJK_RE =
  /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]|[，。、；：？！（）《》「」【】…—]/u;
const LATEX_STRUCTURE_RE = /\\[a-zA-Z]+|[\^_]|\\\\/;
// Function names a writer may legitimately spell out inside a formula.
const MATH_WORDS = new Set([
  "sin",
  "cos",
  "tan",
  "cot",
  "sec",
  "csc",
  "log",
  "exp",
  "lim",
  "max",
  "min",
  "sup",
  "inf",
  "det",
  "dim",
  "gcd",
  "lcm",
  "mod",
  "arg",
]);

// ---------------------------------------------------------------------------
// paren-arg pseudo-LaTeX
// ---------------------------------------------------------------------------

/** 只修这些带花括号参数的命令——圆括号参数是 OCR/外源文本最常见的伪写法。 */
/** 双参数命令（frac 系/上下置）：第二个参数若是圆括号同样要转。 */
const PAREN_ARG_DOUBLE = new Set([
  "frac",
  "dfrac",
  "tfrac",
  "cfrac",
  "binom",
  "dbinom",
  "tbinom",
  "overset",
  "underset",
  "stackrel",
]);

const PAREN_ARG_COMMANDS = new Set([
  "sqrt",
  "frac",
  "binom",
  "text",
  "textbf",
  "textit",
  "textrm",
  "overline",
  "underline",
  "vec",
  "bar",
  "hat",
  "dot",
  "tilde",
  "widehat",
  "widetilde",
  "mathbf",
  "mathrm",
  "mathbb",
  "mathsf",
  "mathtt",
  "boldsymbol",
  "overset",
  "underset",
  "stackrel",
]);

/**
 * `\sqrt(27)`、`\frac(1){3}` — 花括号参数写成了圆括号（OCR、微信识别、
 * 外源文本最常带的伪 LaTeX）。KaTeX 对这类输入直接报错，整段公式挂红。
 * 扫描平衡圆括号后改写为花括号；`\frac(a){b}` 的第二个参数保持不动。
 * 内容含 `$` 或换行不碰（多半不是公式）。
 */
function fixParenArguments(text: string): string {
  let out = "";
  let i = 0;
  while (i < text.length) {
    const ch = text[i];
    if (ch !== "\\") {
      out += ch;
      i += 1;
      continue;
    }
    const cmd = /^\\([a-zA-Z]+)\(/.exec(text.slice(i));
    if (!cmd || !PAREN_ARG_COMMANDS.has(cmd[1])) {
      out += ch;
      i += 1;
      continue;
    }
    // 找平衡的右圆括号
    let depth = 1;
    let j = i + cmd[0].length;
    while (j < text.length && depth > 0) {
      if (text[j] === "(") depth += 1;
      else if (text[j] === ")") depth -= 1;
      else if (text[j] === "\\") j += 1; // 跳过转义
      else if (text[j] === "$" || text[j] === "\n") break;
      j += 1;
    }
    const arg = text.slice(i + cmd[0].length, depth === 0 ? j - 1 : j);
    if (depth !== 0 || !arg || arg.includes("$")) {
      out += text.slice(i, i + cmd[0].length);
      i += cmd[0].length;
      continue;
    }
    out += `${text[i]}${cmd[1]}{${arg}}`;
    i = j;
    // frac 系双参数命令：第二参数也是圆括号时同样转花括号
    if (PAREN_ARG_DOUBLE.has(cmd[1]) && text[i] === "(") {
      let d2 = 1;
      let k = i + 1;
      while (k < text.length && d2 > 0) {
        if (text[k] === "(") d2 += 1;
        else if (text[k] === ")") d2 -= 1;
        else if (text[k] === "\\") k += 1;
        else if (text[k] === "$" || text[k] === "\n") break;
        k += 1;
      }
      if (d2 === 0) {
        out += `{${text.slice(i + 1, k - 1)}}`;
        i = k;
      }
    }
    // `\frac(a){b}` — 第二参数已是花括号则原样保留（已由本循环外文本携带）
  }
  return out;
}

// ---------------------------------------------------------------------------
// masking
// ---------------------------------------------------------------------------

// A printable sentinel rather than a control character: masked text passes
// through regexes, `split`/`join` and (during debugging) the console, and a
// stray placeholder is legible in the output instead of invisible.
const MASK_PREFIX = "@@DTMASK";
const MASK_SUFFIX = "@@";

type Mask = {
  masked: string;
  restore: (value: string) => string;
};

function maskSpans(content: string, regex: RegExp, label: string): Mask {
  const spans: string[] = [];
  const masked = content.replace(regex, (match) => {
    spans.push(match);
    return `${MASK_PREFIX}${label}${spans.length - 1}${MASK_SUFFIX}`;
  });
  const placeholder = new RegExp(
    `${MASK_PREFIX}${label}(\\d+)${MASK_SUFFIX}`,
    "g",
  );
  return {
    masked,
    restore: (value: string) =>
      value.replace(placeholder, (_m, idx: string) => spans[Number(idx)] ?? ""),
  };
}

/**
 * Run a transform over the prose of a markdown document, leaving every fenced
 * code block byte-for-byte intact.
 *
 * Without this a tutorial *about* LaTeX had its own examples rewritten — a
 * ```tex fence containing a `\(x+y\)` sample came out as ` $x+y$ `.
 */
export function mapMarkdownProse(
  content: string,
  transform: (text: string) => string,
): string {
  if (!content.includes("```") && !content.includes("~~~")) {
    return transform(content);
  }

  const lines = content.split("\n");
  const out: string[] = [];
  let prose: string[] = [];
  let fence: string | null = null;

  const flush = () => {
    if (prose.length === 0) return;
    out.push(transform(prose.join("\n")));
    prose = [];
  };

  for (const line of lines) {
    const match = FENCE_LINE_RE.exec(line);
    const marker = match?.[1];

    if (fence) {
      out.push(line);
      // A closing fence carries no info string; a same-char line with one
      // (```tex inside a ```text block) is code content, not a close.
      if (
        marker &&
        marker[0] === fence[0] &&
        marker.length >= fence.length &&
        (match?.[2] ?? "").trim() === ""
      ) {
        fence = null;
      }
      continue;
    }

    if (marker) {
      flush();
      out.push(line);
      fence = marker;
      continue;
    }

    prose.push(line);
  }

  flush();
  return out.join("\n");
}

// ---------------------------------------------------------------------------
// is this maths?
// ---------------------------------------------------------------------------

/** Every `\word` in the fragment is a control sequence KaTeX understands. */
function commandsAreKnown(fragment: string): boolean {
  for (const match of fragment.matchAll(/\\([a-zA-Z]+)/g)) {
    if (!isKnownLatexCommand(match[1])) return false;
  }
  return true;
}

function hasTriggerCommand(fragment: string): boolean {
  for (const match of fragment.matchAll(/\\([a-zA-Z]+)/g)) {
    if (isMathTriggerCommand(match[1])) return true;
  }
  return false;
}

function bracesBalanced(fragment: string): boolean {
  let depth = 0;
  for (let i = 0; i < fragment.length; i += 1) {
    if (fragment[i] === "\\") {
      i += 1;
      continue;
    }
    if (fragment[i] === "{") depth += 1;
    else if (fragment[i] === "}") {
      depth -= 1;
      if (depth < 0) return false;
    }
  }
  return depth === 0;
}

/**
 * Would this body, if it were between delimiters, be a formula rather than
 * prose that happens to sit between two dollar signs?
 *
 * `tight` is remark-math's own shape test (no space just inside the
 * delimiters). A loose body has to work harder to be believed, because a loose
 * `$` is overwhelmingly currency.
 */
function plausibleMathBody(body: string, tight: boolean): boolean {
  const value = body.trim();
  if (!value || value.length > 400 || value.includes("\n\n")) return false;
  if (value.includes(MASK_PREFIX)) return false;

  // Real LaTeX structure settles it, either way round — 但括号不闭合的正文不是
  // 任何渲染器能显示的公式。回答被输出上限截断、续写又重复了公式前缀时
  // （`$E(L_1)=\dfrac{$E(L_1)=…`）就是这样：KaTeX 拿到一个没有参数体的
  // `\dfrac{`，整行刷成红字错误。当散文处理，把美元号转义、保住可读文字；
  // 后面补上闭合的跨度会在下一次渲染时重新判断。
  if (LATEX_STRUCTURE_RE.test(value)) {
    return commandsAreKnown(value) && bracesBalanced(value);
  }

  if (value.length > 60) return false;

  if (CJK_RE.test(value)) {
    // "速度 = 路程/时间" is a formula a Chinese tutor writes; "5 和 " is the gap
    // between two prices. Require the shape of an equation, tightly delimited,
    // and keep it short.
    return tight && value.length <= 40 && /[=+\-*/<>]/.test(value);
  }

  // Latin prose gives itself away with words. `x + y`, `f(x)` and `E = mc` are
  // all formulas; "5 and the value of " is not.
  const words = value.match(/[A-Za-z]{3,}/g) ?? [];
  return words.every((word) => MATH_WORDS.has(word.toLowerCase()));
}

/**
 * 收紧公式体，但不要在闭合定界符门口留下一个反斜杠。
 *
 * `\ ` 是 LaTeX 的控制空格，不是填充。从 `$\psi(0)=\ $` 里 trim 掉它会剩下
 * `\psi(0)=\`，末尾那个反斜杠把闭合的 `$` 转义掉，跨度永远不闭合，整行后文
 * 都被当成源码。恢复控制空格并用空组收尾（`\ {}`）：空格照常显示，闭合定界
 * 符跟在 `}` 后面，跨度仍然是紧的，我们自己的掩码正则也看得见它。
 */
function tightenInlineMathBody(body: string): string {
  const trimmed = body.trim();
  const trailingBackslashes = trimmed.match(/\\+$/)?.[0].length ?? 0;
  return trailingBackslashes % 2 === 1 ? `${trimmed} {}` : trimmed;
}

/**
 * `A+BC=(A+B)(A+C)` — an expression with no LaTeX command in it at all, so
 * nothing in the string itself distinguishes maths from a line of code.
 *
 * Only consulted when the surrounding document already contains real maths:
 * in a page about Boolean algebra a backticked `A + AB = A` is a formula, and
 * leaving it in a monospace box next to three rendered siblings looks more
 * broken than leaving all four unrendered.
 */
function looksLikePlainMathExpression(value: string): boolean {
  if (value.length > 60) return false;
  if (!/^[A-Za-z0-9+\-*/=^_(){}[\]., <>|']+$/.test(value)) return false;
  if (!/[+\-*/=]/.test(value)) return false;
  // Operators that only exist in programming languages.
  if (/[=!<>]=|=>|->|&&|\|\||\+\+|--|\/\//.test(value)) return false;
  // `a[i]` is a subscript in code; maths writes `a_i`.
  if (/\[[A-Za-z_][A-Za-z0-9_]*\]/.test(value)) return false;
  // `MAX_LEN` is an identifier; `a_1` is a subscript.
  if (/[A-Za-z]{2,}_[A-Za-z]{2,}/.test(value)) return false;

  // Multi-letter runs are variables juxtaposed for multiplication (`AB`, `BCD`)
  // or named functions — never lowercase words like `npm run dev`.
  const words = value.match(/[A-Za-z]{2,}/g) ?? [];
  return words.every(
    (word) =>
      MATH_WORDS.has(word.toLowerCase()) ||
      (word.length <= 4 && word === word.toUpperCase()),
  );
}

/** A code span whose contents are a formula, not code. */
function backtickedLatex(inner: string, mathContext: boolean): string | null {
  const value = inner.trim();
  if (!value || value.includes(MASK_PREFIX)) return null;

  // The model wrapped an already-delimited formula in backticks.
  const displayWrapped = /^\$\$([\s\S]+)\$\$$/.exec(value);
  if (displayWrapped) return `$$${tightenInlineMathBody(displayWrapped[1])}$$`;
  const inlineWrapped = /^\$([^$]+)\$$/.exec(value);
  if (inlineWrapped) return `$${tightenInlineMathBody(inlineWrapped[1])}$`;

  // Bare LaTeX in a code span — `\overline{A+B}=\bar{A}\bar{B}`. Demanding a
  // trigger command keeps `$PATH`, `npm run dev` and `a[i] = b` as code.
  if (value.includes("$")) return null;
  if (!hasTriggerCommand(value)) {
    return mathContext && looksLikePlainMathExpression(value)
      ? `$${tightenInlineMathBody(value)}$`
      : null;
  }
  if (!commandsAreKnown(value) || !bracesBalanced(value)) return null;
  return `$${tightenInlineMathBody(value)}$`;
}

// ---------------------------------------------------------------------------
// delimiter conversion
// ---------------------------------------------------------------------------

/**
 * `\\(x\\)` — a JSON escape that survived one decode too few. Only rewritten
 * when both halves are doubled, so a genuine `\\` line break is left alone.
 */
function normalizeDoubledDelimiters(text: string): string {
  let result = text;
  if (/\\\\\(/.test(result) && /\\\\\)/.test(result)) {
    result = result.replace(/\\\\([()])/g, "\\$1");
  }
  if (/\\\\\[/.test(result) && /\\\\\]/.test(result)) {
    result = result.replace(/\\\\([[\]])/g, "\\$1");
  }
  return result;
}

/**
 * `\[` and `\]` are also CommonMark's escapes for literal square brackets, so
 * a bare reference marker `\[1\]` arrives looking exactly like display math.
 * Demand more than a plausible body: real structure, or at least an operator
 * joining two terms.
 */
function looksLikeDisplayMath(body: string): boolean {
  if (!plausibleMathBody(body, true)) return false;
  if (LATEX_STRUCTURE_RE.test(body)) return true;
  return /[=+\-*/<>]/.test(body) && /[A-Za-z0-9]/.test(body);
}

function convertBracketDelimiters(text: string): string {
  return text.replace(/\\\[([\s\S]*?)\\\]/g, (match, expr: string) => {
    const body = expr.trim();
    if (!looksLikeDisplayMath(body)) return match;
    return `\n$$\n${body}\n$$\n`;
  });
}

function convertParenDelimiters(text: string): string {
  return text
    .split("\n")
    .map((line) => {
      // Inside a table row a greedy `\(a | b\)` would merge two cells.
      const pattern = /^\s*\|/.test(line)
        ? /\\\(([^\n|]*?)\\\)/g
        : /\\\(([^\n]*?)\\\)/g;
      return line.replace(pattern, (match, expr: string) => {
        const body = expr.trim();
        if (!body || body.includes("$")) return match;
        return `$${tightenInlineMathBody(body)}$`;
      });
    })
    .join("\n");
}

// ---------------------------------------------------------------------------
// bare LaTeX
// ---------------------------------------------------------------------------

const MATH_PUNCTUATION = new Set([
  "+",
  "-",
  "*",
  "/",
  "=",
  "^",
  "_",
  "<",
  ">",
  "(",
  ")",
  "[",
  "]",
  ",",
  ".",
  "!",
  "'",
  ":",
  ";",
]);

/**
 * After a space, does the formula continue? An operator, a digit, a control
 * sequence or a lone variable keeps it going; an English word ends it, so
 * `\alpha is large` wraps only `\alpha`.
 */
function continuesAfterSpace(line: string, spaceIndex: number): boolean {
  const next = line[spaceIndex + 1];
  if (!next) return false;
  if (next === "\\") {
    const cmd = /^\\([a-zA-Z]+)/.exec(line.slice(spaceIndex + 1));
    return !cmd || isKnownLatexCommand(cmd[1]);
  }
  if (/[0-9]/.test(next)) return true;
  if ("+-*/=^_<>".includes(next)) return true;
  if (/[A-Za-z]/.test(next)) {
    const after = line[spaceIndex + 2];
    return !after || !/[A-Za-z]/.test(after);
  }
  return false;
}

function scanFragmentEnd(
  line: string,
  start: number,
  stopAtPipe: boolean,
): number {
  let i = start;
  let depth = 0;

  while (i < line.length) {
    const ch = line[i];

    if (ch === "\\") {
      const cmd = /^\\([a-zA-Z]+)/.exec(line.slice(i));
      if (cmd) {
        if (!isKnownLatexCommand(cmd[1])) break;
        i += cmd[0].length;
        continue;
      }
      // `\{`, `\\`, `\,` — an escaped single character.
      if (i + 1 >= line.length) break;
      i += 2;
      continue;
    }

    if (ch === "{") {
      depth += 1;
      i += 1;
      continue;
    }
    if (ch === "}") {
      if (depth === 0) break;
      depth -= 1;
      i += 1;
      continue;
    }

    // Inside a group anything goes — `\text{速度}` is legitimate.
    if (depth > 0) {
      if (ch === "`" || ch === "$" || ch === "|" || ch === "@") break;
      i += 1;
      continue;
    }

    if (/[A-Za-z0-9]/.test(ch) || MATH_PUNCTUATION.has(ch)) {
      i += 1;
      continue;
    }
    if (ch === "|") {
      if (stopAtPipe) break;
      i += 1;
      continue;
    }
    if (ch === " ") {
      if (!continuesAfterSpace(line, i)) break;
      i += 1;
      continue;
    }
    break;
  }

  if (depth !== 0) return start;
  // Trailing sentence punctuation belongs to the prose, not the formula.
  while (i > start && " ,.;:!".includes(line[i - 1])) i -= 1;
  return i;
}

/** `2\pi` — a coefficient written straight onto the command. */
function scanFragmentStart(line: string, commandIndex: number): number {
  let i = commandIndex;
  while (i > 0 && /[0-9]/.test(line[i - 1])) i -= 1;
  return i;
}

/** Look up group and script context once, including for backtracked starts. */
function blockedFragmentStarts(line: string): Uint8Array {
  const blocked = new Uint8Array(line.length);
  let depth = 0;
  let previous = "";
  let escaped = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    blocked[i] = Number(depth > 0 || previous === "^" || previous === "_");
    if (!escaped && ch === "{") depth += 1;
    if (!escaped && ch === "}") depth = Math.max(0, depth - 1);
    if (ch !== " " && ch !== "\t") previous = escaped ? "" : ch;
    escaped = !escaped && ch === "\\";
  }
  return blocked;
}

function wrapBareLatexInLine(line: string): string {
  if (!line.includes("\\")) return line;

  const blocked = blockedFragmentStarts(line);
  const stopAtPipe = /^\s*\|/.test(line);
  let out = "";
  let i = 0;

  while (i < line.length) {
    if (line[i] !== "\\") {
      out += line[i];
      i += 1;
      continue;
    }

    const cmd = /^\\([a-zA-Z]+)/.exec(line.slice(i));
    if (!cmd || !isMathTriggerCommand(cmd[1])) {
      const width = cmd ? cmd[0].length : 2;
      out += line.slice(i, i + width);
      i += width;
      continue;
    }

    const start = scanFragmentStart(line, i);
    const end = scanFragmentEnd(line, i, stopAtPipe);
    const fragment = line.slice(start, end);

    if (
      end <= i ||
      blocked[start] ||
      fragment.includes("$") ||
      fragment.includes("`") ||
      fragment.includes(MASK_PREFIX) ||
      !commandsAreKnown(fragment) ||
      !bracesBalanced(fragment)
    ) {
      out += cmd[0];
      i += cmd[0].length;
      continue;
    }

    out = out.slice(0, out.length - (i - start)) + `$${fragment}$`;
    i = end;
  }

  return out;
}

/**
 * `\begin{aligned} ... \end{aligned}` written with no delimiters around it —
 * common from models that assume the host renders full LaTeX.
 */
function wrapBareEnvironments(text: string): string {
  return text.replace(/\\begin\{([a-zA-Z*]+)\}[\s\S]*?\\end\{\1\}/g, (match) =>
    commandsAreKnown(match) ? `\n$$\n${match.trim()}\n$$\n` : match,
  );
}

function wrapBareLatex(text: string): string {
  // Promoting an environment creates a `$$` block of its own; mask it before
  // the per-line pass or `\begin{aligned}` gets wrapped a second time, as
  // `$\begin{aligned}$`, and KaTeX is handed an environment with no body.
  const promoted = maskSpans(wrapBareEnvironments(text), MATH_SPAN_RE, "ENV");
  return promoted.restore(
    promoted.masked.split("\n").map(wrapBareLatexInLine).join("\n"),
  );
}

// ---------------------------------------------------------------------------
// pseudo display math（2026-11-20 P1）
// ---------------------------------------------------------------------------

/** 公式体里出现裸 CJK（`\text{...}` 内的中文标注不算）即判伪。 */
export function bodyHasBareCjk(body: string): boolean {
  const withoutTextBlocks = body.replace(/\\text\s*\{[^{}]*\}/g, "");
  return CJK_RE.test(withoutTextBlocks);
}

/**
 * 模型偶发把叙述文字夹进 `$$...$$`（输出截断拼接尤甚：
 * `$$x^2-(2t+2)x+\left(t^2+答案我真的不能直接给你。……$$`），并且留下
 * 孤立的 `$$`。remark-math 的贪心配对没有任何把关：伪块与孤立定界符会让
 * 后续所有真公式错位吞并，KaTeX 把裸 CJK 当未知字符渲染、`\left` 缺
 * `\right` 直接 parse error——一段回复 29 处公式全部糊掉（实测）。
 *
 * 防线（迭代到稳定，≤12 轮）：
 *   1. 局部特征：`$$` 紧邻裸 CJK（前/后两字符，`\text{}` 内不算）→ 删除；
 *   2. 剩余重新贪心配对，body 含裸 CJK 的伪对 → 整对剥除（错位链断裂，
 *      其后的真公式恢复正确配对；链前段至多损失个别真公式，降级为文字）；
 *   3. 仍落单的 `$$` 原样保留：流式输出里“还没写完的 $$”是常态，
 *      中途改写会让下一段合并时错位（与 escapeStrayDollars 同一契约）。
 */
function bodyHasBareCjkInner(body: string): boolean {
  // 与 bodyHasBareCjk 同源：`\text{中文}` 是行内标注，不算裸 CJK。
  // （这里漏写过一层反斜杠，`\t` 被当成制表符，带中文标注的真公式会被
  //  整对剥掉降级成源码。）
  const withoutTextBlocks = body.replace(/\\text\s*\{[^{}]*\}/g, "");
  return CJK_RE.test(withoutTextBlocks);
}

function isPseudoDisplayDelimiter(text: string, pos: number): boolean {
  // 只认**同一行上紧贴** `$$` 的 CJK：`这是$$x^2$$公式` 是伪定界。
  // 换行是公式块与叙述的分隔——`……：\n$$f(-x)=…$$` 里前一行末尾的
  // 冒号/汉字不属于公式，不该把整块公式判伪（判伪会删掉定界符，后续
  // 贪心配对再把中间几行真内容连同剥掉，2026-11-23 讲解整段源码化）。
  const adjacentCjk = (ch: string): boolean =>
    ch.length > 0 && !/\s/.test(ch) && CJK_RE.test(ch);
  return (
    adjacentCjk(text.slice(pos + 2, pos + 3)) ||
    adjacentCjk(text.slice(pos - 1, pos))
  );
}

function collectDisplayDelimiters(text: string): number[] {
  const positions: number[] = [];
  for (let i = text.indexOf("$$"); i !== -1; i = text.indexOf("$$", i + 2)) {
    if (i > 0 && text[i - 1] === "\\") continue; // 已转义
    positions.push(i);
  }
  return positions;
}

function neutralizePseudoDisplayMath(text: string): string {
  if (!text.includes("$$")) return text;
  let current = text;
  for (let round = 0; round < 12; round++) {
    const before = current;
    // 1. 局部特征：删除紧邻裸 CJK 的伪定界（从后往前删避免偏移）
    const positions = collectDisplayDelimiters(current);
    const pseudo = positions.filter((pos) => isPseudoDisplayDelimiter(current, pos));
    for (const pos of pseudo.reverse()) {
      current = current.slice(0, pos) + current.slice(pos + 2);
    }
    // 2. 重新贪心配对：body 含裸 CJK 的伪对整对剥除
    const positions2 = collectDisplayDelimiters(current);
    const cuts: Array<[number, number]> = [];
    for (let k = 0; k + 1 < positions2.length; k += 2) {
      const body = current.slice(positions2[k] + 2, positions2[k + 1]);
      if (bodyHasBareCjkInner(body)) cuts.push([positions2[k], positions2[k + 1] + 2]);
    }
    for (const [start, end] of cuts.reverse()) {
      current = current.slice(0, start) + current.slice(end);
    }
    if (current === before) break;
  }
  return current;
}

// ---------------------------------------------------------------------------
// abandoned display fences
// ---------------------------------------------------------------------------

// A display fence whose partner is none, to the end of the document.
const DISPLAY_FENCE_OPEN_RE = /^ {0,3}\$\$(?!\s*$)(?!.*\$\$)/;
// An opener this pass already escaped; normalisation must stay idempotent.
const ESCAPED_DISPLAY_FENCE_OPEN_RE = /^ {0,3}\\\$\\\$(?!\s*$)(?!.*\$\$)/;
const DISPLAY_FENCE_BARE_RE = /^ {0,3}\$\$\s*$/;
const DISPLAY_FENCE_CLOSE_RE = /^ {0,3}\${2,}\s*$/;

/**
 * Keep an abandoned `$$` from eating the rest of the answer.
 *
 * 回答被输出上限截断时可能停在展示公式中间，续写又从新段落开始、没有闭合
 * 围栏。micromark 会把后面所有行当成一个公式块交给 KaTeX，渲染失败后整段
 * 变成红字错误，学生看到的就是一堵报错墙。围栏既然没有配对，就把它转义，
 * 让那一行连同公式源码按字面显示，后面的正文恢复正常解析。
 *
 * 已含 TeX 的开启行后面仍可能跟一个配对围栏；新的展示公式会另起块，不能
 * 用来闭合这一块。
 *
 * 被中和的行对后续 prose pass 也要屏蔽：行上剩下的 `\max`、`\Big\` 会被
 * 裸 LaTeX 包裹器再包一次，包成又一个坏公式。
 */
function maskUnclosedDisplayFences(text: string): Mask {
  if (!text.includes("$$")) return { masked: text, restore: (value) => value };
  const spans: string[] = [];
  const lines = text.split("\n");
  let changed = false;

  for (let i = 0; i < lines.length; i += 1) {
    let abandoned = false;
    let escape = false;
    if (ESCAPED_DISPLAY_FENCE_OPEN_RE.test(lines[i])) {
      abandoned = true;
    } else if (DISPLAY_FENCE_OPEN_RE.test(lines[i]) || DISPLAY_FENCE_BARE_RE.test(lines[i])) {
      let close = -1;
      for (let j = i + 1; j < lines.length; j += 1) {
        if (DISPLAY_FENCE_CLOSE_RE.test(lines[j])) {
          close = j;
          break;
        }
        if (/^ {0,3}\$\$/.test(lines[j])) break;
      }
      if (close !== -1) {
        i = close;
        continue;
      }
      abandoned = true;
      escape = true;
    }
    if (!abandoned) continue;
    changed = true;
    spans.push(escape ? lines[i].replace("$$", "\\$\\$") : lines[i]);
    lines[i] = `${MASK_PREFIX}ABANDONED_FENCE${spans.length - 1}${MASK_SUFFIX}`;
  }

  if (!changed) return { masked: text, restore: (value) => value };
  const placeholder = new RegExp(
    `${MASK_PREFIX}ABANDONED_FENCE(\\d+)${MASK_SUFFIX}`,
    "g",
  );
  return {
    masked: lines.join("\n"),
    restore: (value) =>
      value.replace(placeholder, (_m, idx: string) => spans[Number(idx)] ?? ""),
  };
}

// ---------------------------------------------------------------------------
// stray dollars
// ---------------------------------------------------------------------------

/**
 * 模型常写 `$ \frac{5+1}{2}=3 $` / `$ sp^2 $`（美元号内侧带空格），
 * remark-math 的 `$` 规则要求紧贴公式，带空格就整段当普通文本，学生看到
 * 的是原始 LaTeX（2026-12-07 化学卷实测）。
 *
 * 只收紧“看起来确实是公式”的 span：内容含 `\`、`^`、`_` 或花括号，且不含
 * 中文。`$5 and $10` 这类 prose 不动，避免 remark-math 把两段话吞成一个公式。
 */
function tightenSpacedDollarMath(text: string): string {
  return text.replace(/\$(?!\$)([^$\n]{1,400}?)\$(?!\$)/g, (match, body: string) => {
    const trimmed = body.trim();
    if (!trimmed || trimmed === body) return match;
    if (!/[\\^_{}]/.test(trimmed)) return match;
    if (CJK_RE.test(trimmed)) return match;
    return `$${trimmed}$`;
  });
}

/**
 * Escape every `$` that is not delimiting a formula.
 *
 * remark-math pairs dollar signs greedily across a line, so "$5 and $10"
 * renders as the formula "5 and " with both dollars consumed. Left alone that
 * is silent data loss, and it only bites the messages that happen to take the
 * rich renderer — which is why it reads as random.
 */
function escapeStrayDollars(text: string): string {
  let out = "";
  let i = 0;

  while (i < text.length) {
    const ch = text[i];

    if (ch === "\\") {
      out += text.slice(i, i + 2);
      i += 2;
      continue;
    }

    if (ch !== "$") {
      out += ch;
      i += 1;
      continue;
    }

    if (text.startsWith("$$", i)) {
      const close = text.indexOf("$$", i + 2);
      if (close === -1) {
        // Still streaming, or genuinely unbalanced: leave it as written.
        out += text.slice(i);
        break;
      }
      out += text.slice(i, close + 2);
      i = close + 2;
      continue;
    }

    const lineEnd = text.indexOf("\n", i + 1);
    const limit = lineEnd === -1 ? text.length : lineEnd;
    const close = text.indexOf("$", i + 1);

    if (close === -1 || close > limit) {
      // No partner on this line. A lone `$` is currency more often than an
      // unfinished formula, but escaping one mid-stream would flash a
      // backslash at the reader, so leave it: remark-math needs the pair too.
      out += "$";
      i += 1;
      continue;
    }

    const body = text.slice(i + 1, close);
    const tight = !/^\s/.test(body) && !/\s$/.test(body);

    if (!plausibleMathBody(body, tight)) {
      out += "\\$";
      i += 1;
      continue;
    }

    out += `$${body.trim()}$`;
    i = close + 1;
  }

  return out;
}

// ---------------------------------------------------------------------------
// entry points
// ---------------------------------------------------------------------------

function normalizeProse(text: string, mathContext: boolean): string {
  // 伪 LaTeX 圆括号参数最先修——后续所有 pass 都假定看到的是合法命令
  let result = fixParenArguments(text);

  // Unwrap first: this is the one step that reads code spans rather than
  // hiding them.
  result = result.replace(
    INLINE_CODE_SPAN_RE,
    (match, _ticks: string, inner: string) =>
      backtickedLatex(inner, mathContext) ?? match,
  );

  const code = maskSpans(result, INLINE_CODE_SPAN_RE, "CODE");
  result = code.masked;

  // 截断留下的孤立 $$ 必须最先中和，否则后面几步会把它当正常公式处理
  const abandoned = maskUnclosedDisplayFences(result);
  result = abandoned.masked;

  result = tightenSpacedDollarMath(result);
  result = normalizeDoubledDelimiters(result);
  // editor.md examples wrap `\( ... \)` inside `$$ ... $$`; strip the inner
  // pair rather than nesting delimiters.
  result = result.replace(
    /\$\$\s*\\\(([\s\S]*?)\\\)\s*\$\$/g,
    (_match, expr: string) => `\n$$\n${expr.trim()}\n$$\n`,
  );
  result = convertBracketDelimiters(result);
  result = convertParenDelimiters(result);

  const math = maskSpans(result, MATH_SPAN_RE, "MATH");
  result = math.restore(wrapBareLatex(math.masked));
  result = neutralizePseudoDisplayMath(result);
  result = escapeStrayDollars(result);

  return code.restore(abandoned.restore(result));
}

/**
 * Rewrite a model's maths into delimiters remark-math reads correctly.
 * Idempotent: running it on its own output is a no-op.
 */
export function normalizeMathMarkup(content: string): string {
  if (!content) return content;
  const value = String(content);
  // Decided once for the whole document, not per paragraph: the evidence that
  // a page is about maths is usually in a different paragraph from the
  // undecorated expression that needs the benefit of the doubt.
  const mathContext =
    /\$\$/.test(value) ||
    hasInlineMathCandidate(value) ||
    hasBareLatexTrigger(value);
  return mapMarkdownProse(value, (text) => normalizeProse(text, mathContext));
}

/**
 * Does a `$...$` pair in this text read as a formula? Mirrors the decision
 * `escapeStrayDollars` makes, so renderer routing and rendering agree.
 */
export function hasInlineMathCandidate(content: string): boolean {
  if (!content.includes("$")) return false;
  const withoutEscaped = content.replace(/\\\$/g, "");
  for (const match of withoutEscaped.matchAll(/\$([^$\n]{1,400})\$/g)) {
    const body = match[1];
    const tight = !/^\s/.test(body) && !/\s$/.test(body);
    if (plausibleMathBody(body, tight)) return true;
  }
  return false;
}

/**
 * Does this text contain bare LaTeX `normalizeMathMarkup` would wrap? Used to
 * route between the cheap renderer and the KaTeX one, so it has to agree with
 * the normaliser: under-reporting means the formula never reaches KaTeX, while
 * over-reporting only costs a plugin load.
 */
export function hasBareLatexTrigger(content: string): boolean {
  if (!content.includes("\\")) return false;
  for (const match of content.matchAll(/\\([a-zA-Z]+)/g)) {
    if (isMathTriggerCommand(match[1])) return true;
  }
  return false;
}
