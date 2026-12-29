const DEFAULT_SESSION_TITLE = "New conversation";

/**
 * 会话标题只用于列表/面包屑，一行纯文本即可；公式源码在这里转成可读文本，
 * 避免标题里出现 `\(a \times 3\)` 这类原文。
 */
export function mathToPlainTitle(text: string): string {
  let value = text;
  if (!/\\[a-zA-Z]+|\\\(|\\\[|\$/.test(value)) return value.trim();

  value = value
    .replace(/\\\[([\s\S]*?)\\\]/g, (_match, body: string) => ` ${body} `)
    .replace(/\\\(([\s\S]*?)\\\)/g, (_match, body: string) => ` ${body} `)
    .replace(/\$\$([\s\S]*?)\$\$/g, (_match, body: string) => ` ${body} `)
    .replace(/\$([^$\n]+)\$/g, (match: string, body: string) =>
      /\\[a-zA-Z]+|[=^_{}]/.test(body) ? ` ${body} ` : match,
    );
  value = value
    .replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, "$1/$2")
    .replace(/\\sqrt\{([^{}]+)\}/g, "√$1")
    .replace(/\\times/g, "×")
    .replace(/\\div/g, "÷")
    .replace(/\\cdot/g, "·")
    .replace(/\\pm/g, "±")
    .replace(/\\leq/g, "≤")
    .replace(/\\geq/g, "≥")
    .replace(/\\neq/g, "≠")
    .replace(/\\infty/g, "∞")
    .replace(/\\pi/g, "π")
    .replace(/\\alpha/g, "α")
    .replace(/\\beta/g, "β")
    .replace(/\\theta/g, "θ")
    .replace(/\\[a-zA-Z]+/g, "")
    .replace(/[{}]/g, "")
    .replace(/\s+/g, " ");
  return value.trim();
}

export function isPlaceholderSessionTitle(
  title: string | null | undefined,
): boolean {
  const value = (title ?? "").trim();
  return value === "" || value === DEFAULT_SESSION_TITLE;
}

/**
 * Swap the backend sentinel (or empty title) for a localized sidebar label.
 * Real user/LLM titles pass through, with formula source flattened to text.
 */
export function displaySessionTitle(
  title: string | null | undefined,
  placeholderLabel: string,
): string {
  if (isPlaceholderSessionTitle(title)) return placeholderLabel;
  return mathToPlainTitle((title ?? "").trim());
}
