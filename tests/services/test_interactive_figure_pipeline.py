"""Interactive figure attachment survives lesson shell / bundle packaging."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import zipfile


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _load_script(name: str):
    root = _repo_root()
    path = root / "scripts" / name
    spec = importlib.util.spec_from_file_location(f"test_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_builtin_player_shell_carries_interactive_figure(tmp_path):
    module = _load_script("build_builtin_player.py")
    lesson = tmp_path / "lesson.html"
    lesson.write_text("<html><title>x</title></html>", encoding="utf-8")
    figure = {"id": "gear-ratio", "title": "齿轮传动比", "asset": "interactive-figure.html"}
    shell = module.extract_shell_data(
        lesson, {"title": "测试课", "language": "zh", "interactive_figure": figure}
    )
    assert shell["interactive_figure"] == figure


def test_package_lesson_bundle_includes_interactive_figure(tmp_path):
    lesson_dir = tmp_path / "lesson"
    lesson_dir.mkdir()
    (lesson_dir / "lesson.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
    (lesson_dir / "scene.js").write_text("// scene", encoding="utf-8")
    (lesson_dir / "shell.json").write_text(
        json.dumps({"title": "测试课", "language": "zh"}), encoding="utf-8"
    )
    figure = {
        "id": "natural-selection",
        "title": "自然选择",
        "asset": "interactive-figure.html",
    }
    (lesson_dir / "meta.json").write_text(
        json.dumps(
            {
                "card_id": "biology-s034",
                "subject": "biology",
                "title": "自然选择",
                "interactive_figure": figure,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (lesson_dir / "interactive-figure.html").write_text(
        "<!doctype html><title>figure</title>", encoding="utf-8"
    )
    out_dir = tmp_path / "bundles"
    root = _repo_root()
    proc = subprocess.run(
        [
            sys.executable,
            str(root / "scripts" / "package_lesson_bundle.py"),
            "--lesson-dir",
            str(lesson_dir),
            "--lesson-id",
            "biology-s034:standard",
            "--version",
            "1",
            "--out-dir",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    zip_path = out_dir / "biology-s034_standard_v1.zip"
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        manifest = json.loads(zf.read("manifest.json"))
    assert "interactive-figure.html" in names
    assert manifest["interactive_figure"] == figure
    assets = {item["path"]: item for item in manifest["assets"]}
    assert assets["interactive-figure.html"]["mime"] == "text/html"
