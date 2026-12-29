"""Recover a cloze block only when a second read covers every printed blank."""
import re


async def recover_cloze(result, agent, image, grade_band, subject):
    rows = result.get("problems") or []
    # A reader can emit option-only rows alongside the shared passage.
    rows = [r for r in rows if str(r.get("question_text") or r.get("text") or "").strip()]
    if len(rows) != 1:
        return result
    text = str(rows[0].get("question_text") or rows[0].get("text") or "")
    match = re.match(r"\s*[（(](\d{1,2})\s*[-～–]\s*(\d{1,2})[）)]", text)
    if not match:
        return result
    start, end = map(int, match.groups())
    if not 1 <= end - start <= 11:
        return result
    nums = list(range(start, end + 1))
    body = text[match.end():]
    # OCR sometimes strips some or all underlines. Require ordered inline
    # numbers, then independently verify every option set on the second read.
    cursor = 0
    for n in nums:
        marker = re.search(rf"(?<!\d){n}(?!\d)", body[cursor:])
        if not marker:
            return result
        cursor += marker.end()
    if len(nums) < 3 and "_" not in body:
        return result
    passage = re.sub(r"(?:\s*\d{1,2}[.．]\s*)+$", "", text)
    retry = await agent.process(
        image, grade_band=grade_band, subject=subject, focus_box=None,
        hint_text="整页题组按独立印刷题号拆分，完形填空每一空独立成题。每题题干以本题编号和句点开头，保留共享材料和本题独立的A、B、C、D选项。单纯材料、页码及跨页题组标题不能单独算题。若本页只有材料没有作答项，返回空题目数组。",
    )
    items = retry.get("problems") or []
    if not retry.get("ok") or len(items) != len(nums):
        return result
    rebuilt = []
    for n, row in zip(nums, items):
        question = str(row.get("question_text") or row.get("text") or "").strip()
        opts = row.get("options") or {}
        if not re.match(rf"^{n}[.．]", question) or not isinstance(opts, dict):
            return result
        if not all(str(opts.get(k) or "").strip() for k in "ABCD"):
            return result
        rebuilt.append({**row, "question_text": f"{n}. 第{n}空\n{passage}"})
    return {**retry, "problems": rebuilt}
