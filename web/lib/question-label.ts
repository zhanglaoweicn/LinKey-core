// Display only. Keep the complete question and shared material for submission.
export function readingStem(text: string) {
  const tagged = /^\s*【材料】[\s\S]*?【\/材料】\s*(\S[\s\S]*)$/u.exec(text);
  if (tagged) return tagged[1];
  const header = /^\s*Read the passage and answer questions?\s+([1-9]\d?)\s*(?:and|to|[-–])\s*[1-9]\d?\.\s*\n/i.exec(text);
  if (header) {
    const body = text.slice(header[0].length);
    const start = body.search(new RegExp("^" + header[1] + "[.、)]\\s+", "m"));
    if (start >= 0) return body.slice(start);
  }
  return text;
}

type Item = {question_text?: string; text?: string};

export function printedNumber(item?: Item) {
  const value = readingStem(item?.question_text ?? item?.text ?? "").normalize("NFKC");
  const match = /^\s*(?:第\s*(\d{1,3})\s*题|(\d{1,3})\s*(?:[、。]|[.](?!\d)))/.exec(value);
  return Number(match?.[1] || match?.[2]) || null;
}

// A fallback ordinal must not collide with an actual printed number.
export function questionBadge(items: Item[], i: number) {
  const n = printedNumber(items[i]);
  if (n && items.filter(p => printedNumber(p) === n).length === 1) return String(n);
  return items.some(p => printedNumber(p)) ? "#" + (i+1) : String(i+1);
}

export function questionLabel(items: Item[], i: number) {
  const badge = questionBadge(items,i);
  return badge.startsWith("#") || !printedNumber(items[i]) ? "第 " + (i+1) + " 个" : "第 " + badge + " 题";
}

export function missingNumbers(items: Item[]) {
  const nums = items.map(printedNumber).filter((n): n is number => n !== null);
  if (nums.length !== items.length || new Set(nums).size !== nums.length) return [];
  const gaps: number[] = [];
  for (let i=1;i<nums.length;i++) {
    const diff = nums[i]-nums[i-1];
    if (diff < 1 || diff > 4) return [];
    for (let n=nums[i-1]+1;n<nums[i];n++) gaps.push(n);
  }
  return gaps;
}
