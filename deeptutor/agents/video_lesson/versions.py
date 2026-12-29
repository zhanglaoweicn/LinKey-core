"""Immutable local lesson versions scoped to the resolved lesson source."""
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import tempfile
import uuid

from .repair import RepairError

KEY = re.compile(r"[0-9]{14}-[a-f0-9]{12}")
ACTIONS = {"timing":"动画", "voice":"配音", "picture":"换图", "rewrite":"AI 重讲", "redraw":"AI 重绘"}
FILES = ("lesson-spec.json", "voice.ts", "lesson-delivery.json", "lesson.html")


def directory(root):
    home = root / "revisions"
    if home.resolve() != home:
        raise RepairError("修订目录不可用。")
    return home


def resolve(root, version):
    if version == "":
        return root
    if not isinstance(version, str) or not KEY.fullmatch(version):
        raise RepairError("版本编号无效。")
    path = directory(root) / version
    if path.resolve()!=path or not path.is_dir() or any(
        (path/name).resolve()!=path/name or not (path/name).is_file() for name in FILES):
        raise RepairError("此版本不完整或已删除。")
    return path


def history(root):
    home = directory(root)
    result = []
    if not home.is_dir():
        return result
    for folder in sorted(home.iterdir(), reverse=True):
        if not KEY.fullmatch(folder.name):
            continue
        try:
            record = resolve(root,folder.name) / "version.json"
            if record.resolve()!=record:
                continue
            info = json.loads(record.read_text(encoding="utf8"))
            size = sum((folder/name).stat().st_size for name in (*FILES, "version.json"))
            result.append({"bytes":size, "id":folder.name,"label":info["label"],"parent":info["parent"]})
        except (RepairError,OSError,ValueError,KeyError,TypeError):
            continue
    return result


def save(root: Path, temp: Path, data):
    home = directory(root)
    home.mkdir(exist_ok=True)
    needed = sum((temp/name).stat().st_size for name in FILES)
    if shutil.disk_usage(home).free < needed:
        raise RepairError("磁盘空间不足，请先清理不再需要的修订版。")
    now = datetime.now()
    version = now.strftime("%Y%m%d%H%M%S-") + uuid.uuid4().hex[:12]
    info = {"parent":data.get("version",""),
            "label":f"{now:%m-%d %H:%M:%S} · 第{data['index']+1}幕 · {ACTIONS[data['mode']]}"}
    with tempfile.TemporaryDirectory(dir=home, prefix=".working-") as work:
        staging = Path(work) / "copy"
        staging.mkdir()
        for name in FILES:
            shutil.copyfile(temp/name,staging/name)
        (staging/"version.json").write_text(json.dumps(info,ensure_ascii=False),encoding="utf8")
        staging.rename(home/version)
    return version

def remove(root, version):
    """Remove exactly one complete snapshot. Children store full independent copies."""
    if not version:
        raise RepairError("不能删除原课件。")
    folder = resolve(root, version)
    expected = {*FILES, "version.json"}
    if {p.name for p in folder.iterdir()} != expected or any(
        not p.is_file() or p.resolve()!=p for p in folder.iterdir()
    ):
        raise RepairError("版本目录含其他文件，已停止删除。")
    for name in (*FILES, "version.json"):
        (folder/name).unlink()
    folder.rmdir()
