"""存量原卷档案学段回填：按卷名关键词推断 grade_band，写回每条 read 的 band。

数据事实（2026-11-16）：全部 44 份档案的 reads[].band 为空——拍题页发起读题时
前端未携带学段（学生档案学段入口未做），导致试题集的学段筛选无数据可用。
本脚本按卷名推断一次性回填；匹配不到的留空（不出现在学段 chips）。
回填结果可在"修正识别错误/会话改名"路径人工覆盖。

跑法（仓库根 vendor/DeepTutor 的上级）：
    python scripts/backfill_session_bands.py <portable_data_root>
    例：python scripts/backfill_session_bands.py out/LinKey-0.3.6-portable/data
"""
import json
import re
import sys
from pathlib import Path

RULES = [
    (re.compile(r"高三|初三|九年级|中考"), "senior_high"),
    (re.compile(r"高考"), "senior_high"),
    (re.compile(r"初三"), "junior"),
    (re.compile(r"高二|高一|十年级|高一下|高二上"), "senior_high"),
    (re.compile(r"初中|七下|七年级|八年级|七年级期末|中考模拟"), "junior"),
    (re.compile(r"六年级|小学|五年级|四年级"), "primary_high"),
]


def infer_band(name: str) -> str:
    text = name or ""
    # 先试初中/高中关键词（顺序敏感：初三优先于高一，避免"初三化学期末"命中"高一"）
    if re.search(r"初三|九年级|中考", text):
        return "junior"
    if re.search(r"高三|高考|高三上|高三下", text):
        return "senior_high"
    if re.search(r"初中|七年级|七下|八年级", text):
        return "junior"
    if re.search(r"高二|高一", text):
        return "senior_high"
    if re.search(r"六年级|小学|五年级|四年级", text):
        return "primary_high"
    return ""


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data")
    sessions = root / "homework_sessions"
    if not sessions.is_dir():
        sys.exit(f"[错误] 会话目录不存在：{sessions}")
    filled = 0
    for p in sorted(sessions.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        name = str(d.get("name") or "")
        band = infer_band(name)
        if not band:
            print(f"  跳过（卷名无法推断学段）：{name[:40]}")
            continue
        changed = False
        for r in d.get("reads", []):
            if not (r.get("band") or "").strip():
                r["band"] = band
                changed = True
        if changed:
            p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            filled += 1
            print(f"  回填 {band}: {name[:44]}")
    print(f"完成：{filled} 份会话已回填")


if __name__ == "__main__":
    main()
