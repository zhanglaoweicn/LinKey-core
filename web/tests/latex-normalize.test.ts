import test from "node:test";
import assert from "node:assert/strict";
import {
  hasBareLatexTrigger,
  hasInlineMathCandidate,
  normalizeMathMarkup,
} from "../lib/latex-normalize";
import { hasMarkdownMath } from "../lib/latex";

// ---------------------------------------------------------------------------
// formulas the model did not delimit at all
// ---------------------------------------------------------------------------

test("bare LaTeX in Chinese prose is wrapped", () => {
  assert.equal(
    normalizeMathMarkup("反演律 \\overline{A+B}=\\bar{A}\\bar{B} 必须熟练。"),
    "反演律 $\\overline{A+B}=\\bar{A}\\bar{B}$ 必须熟练。",
  );
  assert.equal(
    normalizeMathMarkup("则 \\frac{a}{b} = c 成立。"),
    "则 $\\frac{a}{b} = c$ 成立。",
  );
  assert.equal(
    normalizeMathMarkup("答案是 \\boxed{42}。"),
    "答案是 $\\boxed{42}$。",
  );
});

test("bare LaTeX stops at the first English word", () => {
  assert.equal(
    normalizeMathMarkup("The value \\alpha is large here."),
    "The value $\\alpha$ is large here.",
  );
});

test("a bare environment is promoted to display math exactly once", () => {
  const result = normalizeMathMarkup(
    "\\begin{aligned}\na &= b \\\\\nc &= d\n\\end{aligned}",
  );

  assert.ok(result.includes("$$\n\\begin{aligned}"));
  assert.ok(
    !result.includes("$\\begin{aligned}$"),
    "the environment must not also be wrapped as inline math",
  );
});

test("bare LaTeX inside a table cell stays inside its cell", () => {
  assert.equal(
    normalizeMathMarkup("| 公式 | 说明 |\n| --- | --- |\n| \\sqrt{x^2+1} | 模长 |"),
    "| 公式 | 说明 |\n| --- | --- |\n| $\\sqrt{x^2+1}$ | 模长 |",
  );
});

// ---------------------------------------------------------------------------
// formulas the model put in a code span
// ---------------------------------------------------------------------------

test("a code span holding only LaTeX becomes maths", () => {
  assert.equal(
    normalizeMathMarkup("反演律 `\\overline{A+B}=\\bar{A}\\bar{B}` 必须熟练。"),
    "反演律 $\\overline{A+B}=\\bar{A}\\bar{B}$ 必须熟练。",
  );
  assert.equal(
    normalizeMathMarkup("公式 `$\\bar{A}$` 如上。"),
    "公式 $\\bar{A}$ 如上。",
  );
});

test("a code span holding code stays code", () => {
  for (const input of [
    "用 `$PATH` 变量。",
    "运行 `npm run dev` 启动。",
    "注意 `a[i] = b + 1` 这一行。",
  ]) {
    assert.equal(normalizeMathMarkup(input), input);
  }
});

// ---------------------------------------------------------------------------
// backslashes that are not maths
// ---------------------------------------------------------------------------

test("paths, regexes and Markdown escapes are left alone", () => {
  for (const input of [
    "把文件放到 C:\\Users\\frank\\Desktop 目录。",
    "用 \\d+ 匹配数字。",
    "字面 \\*星号\\* 与 \\_下划线\\_。",
    "参考文献 \\[1\\] 指出该结论。",
  ]) {
    assert.equal(normalizeMathMarkup(input), input);
  }
});

test("fenced code is never rewritten", () => {
  const input = "```tex\n\\(x+y\\)\n```";
  assert.equal(normalizeMathMarkup(input), input);
});

test("an info-bearing inner fence line does not close the block", () => {
  // The inner ```tex line carries an info string, so per CommonMark it is code
  // content, not a closing fence. The whole input is one code block and must
  // pass through untouched.
  const input = "```text\n```tex\n\\(x+y\\)\n```";
  assert.equal(normalizeMathMarkup(input), input);
});

// ---------------------------------------------------------------------------
// delimiters the model chose instead of $
// ---------------------------------------------------------------------------

test("backslash delimiters become dollars without padding", () => {
  assert.equal(
    normalizeMathMarkup("由此可得 \\( x + y = z \\) 成立。"),
    "由此可得 $x + y = z$ 成立。",
  );
  assert.equal(
    normalizeMathMarkup("由 \\(a\\) 到 \\(b\\)，再到 \\(c\\)。"),
    "由 $a$ 到 $b$，再到 $c$。",
  );
});

test("a doubly-escaped delimiter is repaired", () => {
  assert.equal(
    normalizeMathMarkup("由此可得 \\\\(x+y\\\\) 成立。"),
    "由此可得 $x+y$ 成立。",
  );
});

test("an inline paren formula never merges two table cells", () => {
  const input = "| \\(a | b\\) |\n| --- |\n| x |";
  assert.equal(normalizeMathMarkup(input), input);
});

test("a loose $ pair is tightened rather than dropped", () => {
  assert.equal(
    normalizeMathMarkup("由此 $ x + y $ 成立。"),
    "由此 $x + y$ 成立。",
  );
});

// ---------------------------------------------------------------------------
// dollars that are money
// ---------------------------------------------------------------------------

test("currency is escaped so remark-math cannot swallow it", () => {
  assert.equal(
    normalizeMathMarkup("价格 $100 起，另加 $20 运费和 $5 税。"),
    "价格 \\$100 起，另加 \\$20 运费和 $5 税。",
  );
  assert.equal(
    normalizeMathMarkup("It costs $5 and the value of $x$ is 2."),
    "It costs \\$5 and the value of $x$ is 2.",
  );
});

test("real formulas survive the same pass", () => {
  for (const input of [
    "设 $x^2+y^2=z^2$ 成立。",
    "设 $x$ 为变量，$y$ 为常量。",
    "$\\text{速度} = \\frac{s}{t}$",
    "已知 $速度 = 路程/时间$ 求解。",
    "$$\n\\overline{A+B}=\\bar{A}\\bar{B}\n$$",
  ]) {
    assert.equal(normalizeMathMarkup(input), input);
  }
});

test("an unfinished formula is left alone while streaming", () => {
  assert.equal(normalizeMathMarkup("设 $x^2"), "设 $x^2");
});

// ---------------------------------------------------------------------------
// invariants
// ---------------------------------------------------------------------------

test("normalisation is idempotent", () => {
  for (const input of [
    "反演律 \\overline{A+B}=\\bar{A}\\bar{B} 必须熟练。",
    "价格 $100 起，另加 $20 运费。",
    "由此可得 \\(x+y\\) 成立。",
    "\\begin{aligned}\na &= b\n\\end{aligned}",
    "反演律 `\\bar{A}` 如上。",
  ]) {
    const once = normalizeMathMarkup(input);
    assert.equal(normalizeMathMarkup(once), once, input);
  }
});

test("routing agrees with what normalisation produces", () => {
  const shouldRender = [
    "反演律 \\overline{A+B}=\\bar{A}\\bar{B} 必须熟练。",
    "反演律 `\\overline{A+B}` 必须熟练。",
    "由此 $ x + y $ 成立。",
    "答案是 \\boxed{42}。",
  ];
  for (const input of shouldRender) {
    assert.equal(hasMarkdownMath(input), true, input);
    assert.notEqual(normalizeMathMarkup(input), input, input);
  }

  const shouldNot = [
    "价格是 $5 和 $10。",
    "把文件放到 C:\\Users\\frank\\Desktop 目录。",
    "运行 `npm run dev` 启动。",
  ];
  for (const input of shouldNot) {
    assert.equal(hasMarkdownMath(input), false, input);
  }
});

test("the routing predicates answer on their own terms", () => {
  assert.equal(hasInlineMathCandidate("设 $x=1$ 成立"), true);
  assert.equal(hasInlineMathCandidate("Tickets cost $5 and $10."), false);
  assert.equal(hasInlineMathCandidate("no dollars here"), false);

  assert.equal(hasBareLatexTrigger("用 \\overline{A} 表示"), true);
  assert.equal(hasBareLatexTrigger("C:\\Users\\frank"), false);
  assert.equal(hasBareLatexTrigger("no backslash"), false);
});

test("display math after a Chinese line keeps its delimiters", () => {
  // 换行后的 `$$` 是独立公式块——前一行末尾的中文标点/汉字不是“伪定界”
  // 证据。误判会删掉定界符，并让后续贪心配对吃掉中间几行真内容。
  const input =
    "把每个 x 换成 $-x$：\n$$f(-x)=2(-x)+\\frac{m}{-x}$$\n\n**第 2 步**\n$$f(x_2)-f(x_1)=0$$\n\n后文";
  assert.equal(normalizeMathMarkup(input), input);
});

test("consecutive display blocks keep the prose between them", () => {
  const input =
    "**第 1 步**\n$$a=1$$\n\n**第 2 步 列等式**　由 $a=1$ 得\n$$b=2$$\n\n**第 3 步**\n$$c=3$$";
  assert.equal(normalizeMathMarkup(input), input);
});

test("display math with a Chinese \\text label survives", () => {
  const input = "$$\\text{单位：米}$$";
  assert.equal(normalizeMathMarkup(input), input);
});

// ---------------------------------------------------------------------------
// 移植自上游 #3332 / #3336：分组内裸触发器、被截断的展示围栏
// ---------------------------------------------------------------------------

test("a trigger inside an open group or script does not split the expression", () => {
  // `\tau` 是上标组内的操作数，不是公式起点。从命令处开始包裹会把 `$` 塞进
  // `{…}` 里（`x^{($\tau)$}`），反而破坏整个表达式。
  assert.equal(normalizeMathMarkup("x^{(\\tau)}"), "x^{(\\tau)}");
  assert.equal(normalizeMathMarkup("x^\\tau"), "x^\\tau");
  assert.equal(normalizeMathMarkup("x^{2\\tau}"), "x^{2\\tau}");
});

test("a display fence cut off mid-formula does not swallow the prose after it", () => {
  // 回答在 `$$…\Big\` 处被输出上限截断，续写从新段落开始且没有闭合围栏；
  // micromark 会把后面所有行当成一个公式块，下面的正文必须仍按正文渲染。
  const truncated = [
    "所以",
    "",
    "$$\\{\\tau<\\infty\\}=\\Big\\{\\max_{t\\ge 0}\\big(S(t)-ct\\big)>u\\Big\\### 2（续）把破产改写成「一个随机变量的分布」",
    "",
    "定义最大总损失",
    "",
    "$$L=\\max_{t\\ge 0}\\big(S(t)-ct\\big)\\ \\ge 0 .$$",
    "",
    "破产概率就是 $L$ 的生存函数。",
  ].join("\n");

  const result = normalizeMathMarkup(truncated);

  assert.ok(result.includes("\\$\\$\\{\\tau<\\infty\\}"), result);
  assert.ok(result.includes("$$L=\\max"), result);
  assert.ok(result.includes("破产概率就是 $L$ 的生存函数。"), result);
  assert.equal(normalizeMathMarkup(result), result, "idempotent");
});

test("a fence alone on its line with no closer is escaped", () => {
  const result = normalizeMathMarkup("引入\n\n$$\n\\frac{1}{2}\n\n结尾");
  assert.ok(result.includes("\\$\\$"), result);
  assert.ok(result.includes("结尾"), result);
});

test("a closed display block and a one-line $$ pair are left alone", () => {
  for (const input of ["$$\n\\frac{1}{2}\n$$", "$$x +\ny\n$$", "单行展示 $$x+y$$ 公式"]) {
    assert.equal(normalizeMathMarkup(input), input, input);
  }
});
