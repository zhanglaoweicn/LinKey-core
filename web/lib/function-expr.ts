/**
 * Small, safe single-variable expression evaluator for the function lab.
 *
 * It mirrors the backend's whitelist (numbers, x, slider parameters, + - * /,
 * powers, parentheses and a small function set). It never calls eval/Function,
 * so model-supplied text cannot execute arbitrary JavaScript in the browser.
 */

type Token =
  | { kind: "num"; value: string }
  | { kind: "name"; value: string }
  | { kind: "op"; value: string }
  | { kind: "lparen"; value: string }
  | { kind: "rparen"; value: string }
  | { kind: "eof"; value: string };

const FUNCTIONS: Record<string, (value: number) => number> = {
  sin: Math.sin,
  cos: Math.cos,
  tan: Math.tan,
  sqrt: Math.sqrt,
  abs: Math.abs,
  ln: Math.log,
  log: Math.log10,
  log10: Math.log10,
  exp: Math.exp,
};

const CONSTANTS: Record<string, number> = {
  pi: Math.PI,
  e: Math.E,
};

const TRANSLATE: Record<string, string> = {
  "×": "*",
  "·": "*",
  "÷": "/",
  "−": "-",
  "－": "-",
  "＋": "+",
  "（": "(",
  "）": ")",
  "　": " ",
  "²": "^2",
  "³": "^3",
};

function normalize(source: string): string {
  let out = "";
  for (const ch of source) out += TRANSLATE[ch] ?? ch;
  return out;
}

function tokenize(source: string): Token[] {
  const text = normalize(source);
  const tokens: Token[] = [];
  let i = 0;
  while (i < text.length) {
    const ch = text[i];
    if (/\s/.test(ch)) {
      i += 1;
      continue;
    }
    if (ch === "(") {
      tokens.push({ kind: "lparen", value: ch });
      i += 1;
      continue;
    }
    if (ch === ")") {
      tokens.push({ kind: "rparen", value: ch });
      i += 1;
      continue;
    }
    if ("+-*/^".includes(ch)) {
      tokens.push({ kind: "op", value: ch });
      i += 1;
      continue;
    }
    if (/[0-9.]/.test(ch)) {
      const match = text.slice(i).match(/^(?:\d+(?:\.\d*)?|\.\d+)/);
      if (!match) throw new Error(`无法识别数字位置 ${i}`);
      tokens.push({ kind: "num", value: match[0] });
      i += match[0].length;
      continue;
    }
    if (/[A-Za-z_]/.test(ch)) {
      const match = text.slice(i).match(/^[A-Za-z_][A-Za-z0-9_]*/);
      if (!match) throw new Error(`无法识别符号位置 ${i}`);
      tokens.push({ kind: "name", value: match[0] });
      i += match[0].length;
      continue;
    }
    throw new Error(`不支持的字符: ${ch}`);
  }
  tokens.push({ kind: "eof", value: "" });
  return tokens;
}

class Parser {
  private tokens: Token[];
  private index = 0;
  private x: number;
  private params: Record<string, number>;

  constructor(tokens: Token[], x: number, params: Record<string, number>) {
    this.tokens = tokens;
    this.x = x;
    this.params = params;
  }

  private peek(): Token {
    return this.tokens[this.index];
  }

  private next(): Token {
    return this.tokens[this.index++];
  }

  parse(): number {
    const value = this.parseExpression();
    if (this.peek().kind !== "eof") throw new Error("表达式末尾有多余内容");
    return value;
  }

  private parseExpression(): number {
    let value = this.parseTerm();
    while (this.peek().kind === "op" && (this.peek().value === "+" || this.peek().value === "-")) {
      const op = this.next().value;
      const right = this.parseTerm();
      value = op === "+" ? value + right : value - right;
    }
    return value;
  }

  private startsPrimary(token: Token): boolean {
    return token.kind === "num" || token.kind === "name" || token.kind === "lparen";
  }

  private parseTerm(): number {
    let value = this.parseUnary();
    for (;;) {
      const token = this.peek();
      if (token.kind === "op" && (token.value === "*" || token.value === "/")) {
        const op = this.next().value;
        const right = this.parseUnary();
        value = op === "*" ? value * right : value / right;
        continue;
      }
      // Implicit multiplication: 2x, 2sin(x), (x+1)(x-1)
      if (this.startsPrimary(token)) {
        const right = this.parseUnary();
        value *= right;
        continue;
      }
      return value;
    }
  }

  private parseUnary(): number {
    const token = this.peek();
    if (token.kind === "op" && (token.value === "+" || token.value === "-")) {
      this.next();
      const value = this.parseUnary();
      return token.value === "-" ? -value : value;
    }
    return this.parsePower();
  }

  private parsePower(): number {
    const base = this.parsePrimary();
    if (this.peek().kind === "op" && this.peek().value === "^") {
      this.next();
      const exponent = this.parseUnary();
      return Math.pow(base, exponent);
    }
    return base;
  }

  private parsePrimary(): number {
    const token = this.next();
    if (token.kind === "num") return Number(token.value);
    if (token.kind === "lparen") {
      const value = this.parseExpression();
      const close = this.next();
      if (close.kind !== "rparen") throw new Error("缺少右括号");
      return value;
    }
    if (token.kind === "name") {
      const name = token.value;
      if (this.peek().kind === "lparen") {
        const fn = FUNCTIONS[name];
        if (!fn) throw new Error(`不支持的函数: ${name}`);
        this.next();
        const argument = this.parseExpression();
        const close = this.next();
        if (close.kind !== "rparen") throw new Error("函数缺少右括号");
        return fn(argument);
      }
      if (name === "x") return this.x;
      if (name in CONSTANTS) return CONSTANTS[name];
      if (name in this.params) return this.params[name];
      throw new Error(`未知符号: ${name}`);
    }
    throw new Error("表达式不完整");
  }
}

export function evaluateFunctionExpression(
  expression: string,
  x: number,
  params: Record<string, number>,
): number {
  return new Parser(tokenize(expression), x, params).parse();
}

export function sampleFunctionCurve(
  expression: string,
  xMin: number,
  xMax: number,
  params: Record<string, number>,
  samples = 161,
): Array<Array<[number, number]>> {
  if (!(xMax > xMin) || !Number.isFinite(xMin) || !Number.isFinite(xMax)) return [];
  const count = Math.max(2, Math.min(401, Math.floor(samples)));
  const segments: Array<Array<[number, number]>> = [];
  let current: Array<[number, number]> = [];
  let previous: [number, number] | null = null;
  for (let i = 0; i < count; i++) {
    const x = xMin + ((xMax - xMin) * i) / (count - 1);
    let y = Number.NaN;
    try {
      y = evaluateFunctionExpression(expression, x, params);
    } catch {
      y = Number.NaN;
    }
    if (!Number.isFinite(y) || Math.abs(y) > 1e6) {
      if (current.length >= 2) segments.push(current);
      current = [];
      previous = null;
      continue;
    }
    const roundedX = Number(x.toFixed(4));
    const roundedY = Number(y.toFixed(4));
    if (
      previous &&
      previous[1] * roundedY < 0 &&
      Math.abs(previous[1]) > 100 &&
      Math.abs(roundedY) > 100
    ) {
      if (current.length >= 2) segments.push(current);
      current = [];
    }
    current.push([roundedX, roundedY]);
    previous = [roundedX, roundedY];
  }
  if (current.length >= 2) segments.push(current);
  return segments;
}
