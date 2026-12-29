"""Export learning records without traversing settings, databases or arbitrary trees."""
import json
import os
from pathlib import Path
import re
import tempfile
import time
import uuid
import zipfile

_SECRET = re.compile(r"(?i)(?:\b(?:sk-|ark-|ghp_|github_pat_)[a-z0-9_-]{12,}|\bbearer\s+\S+|-----BEGIN [^-]*PRIVATE KEY-----)")
_FIELDS = ("apikey", "accesskey", "secret", "password", "passwd", "token", "authorization",
           "credential", "privatekey", "cookie", "modelconfig", "providerconfig", "pin")


def _clean(value):
    if isinstance(value, dict):
        result = {}
        for k, v in value.items():
            name = re.sub("[^a-z0-9]", "", k.lower())
            if name in ("key", "auth", "headers", "settings", "config") or name.endswith(_FIELDS) or any(field in name for field in ("apikey", "secret", "password", "accesstoken", "privatekey")):
                continue
            if not _SECRET.search(k):
                result[k] = _clean(v)
        return result
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, str):
        return _SECRET.sub("[已隐藏]", value)
    return value


def _plain(root: Path, path: Path) -> bool:
    if not path.is_file() or path.stat().st_nlink != 1:
        return False
    return path.resolve() == root / path.relative_to(root)


def create_backup(home: Path) -> dict:
    root = home.resolve()
    dest = root / "backups"
    dest.mkdir(exist_ok=True)
    if dest.resolve() != dest:
        raise ValueError("Unexpected backup directory")
    ident = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    target = dest / f"LinKey-backup-{ident}.zip"
    prefix = "LinKey-backup/"
    count = 0
    with tempfile.NamedTemporaryFile(dir=dest, suffix=".part", delete=False) as tmp:
        partial = Path(tmp.name)
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
            def write_json(path, value):
                nonlocal count
                z.writestr(prefix + path.relative_to(root).as_posix(),
                           json.dumps(_clean(value), ensure_ascii=False))
                count += 1

            folder = root / "data/homework_sessions"
            if folder.resolve() == folder:
                for path in sorted(folder.glob("*.json")):
                    if not _plain(root, path) or not re.fullmatch("[a-f0-9]{12}", path.stem):
                        continue
                    session = json.loads(path.read_bytes())
                    if isinstance(session, dict) and isinstance(session.get("reads"), list):
                        write_json(path, session)

            errors = root / "mistakes/mistakes.json"
            if _plain(root, errors):
                data = json.loads(errors.read_bytes())
                records = data.get("mistakes") if isinstance(data, dict) else None
                if not isinstance(records, list) or not all(isinstance(item, dict) for item in records):
                    raise ValueError("Invalid mistakes")
                write_json(errors, data)
                for name in sorted({str(item.get("snapshot_path") or "") for item in records}):
                    if not name or Path(name).name != name or ":" in name or _SECRET.search(name):
                        continue
                    image = errors.parent / name
                    if image.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"} or not _plain(root, image):
                        continue
                    blob = image.read_bytes()
                    if blob.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")) or (blob[:4] == b"RIFF" and blob[8:12] == b"WEBP"):
                        z.writestr(prefix + "mistakes/" + name, blob)
                        count += 1

            events = root / "practice/events.jsonl"
            if _plain(root, events):
                with events.open(encoding="utf8") as lines, z.open(prefix+"practice/events.jsonl", "w") as output:
                    for line in lines:
                        if line.strip():
                            event = json.loads(line)
                            if not isinstance(event, dict) or "kind" not in event:
                                raise ValueError("Invalid event")
                            output.write((json.dumps(_clean(event), ensure_ascii=False)+"\n").encode())
                count += 1
            z.writestr(prefix+"manifest.json", json.dumps({
                "app": "LinKey", "format": 2, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "files": count, "includes": ["data/homework_sessions", "mistakes", "practice"],
                "note": "仅含个人学习资料，请勿转发。退出应用后先备份现有资料，再按相对路径恢复。错题和练习的同名文件请勿直接覆盖。密钥需重新配置。"
            }, ensure_ascii=False))
        if not count:
            raise ValueError("No learning records")
        size = partial.stat().st_size
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return {"ok": True, "path": str(target), "bytes": size, "files": count, "skipped": []}
