"""Read exact narration lines from already cached lessons. No second copy of the audio."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .narration import clips_from_voice_module

_LIMIT = 16 * 1024 * 1024
_MARK = "voice-index-v1.json"


def audio_scope(learner, workspace, language, grade, provider, revision, question, figure):
    if not learner or not provider or not revision or revision == "default":
        return ""
    data = ["voice-v1", learner, workspace, language, grade, provider, revision, question, figure]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def _read(path: Path, limit: int):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        return b""
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    return data if len(data) <= limit else b""


def index_voice(folder: Path, scope: str):
    """Publish only after non-degraded delivery. Index invalidates on any module change."""
    if not scope:
        return
    tmp = None
    try:
        data = _read(folder / "voice.ts", _LIMIT)
        if not data:
            return
        with NamedTemporaryFile(dir=folder, delete=False, mode="w", encoding="ascii") as f:
            tmp = Path(f.name)
            json.dump([scope, hashlib.sha256(data).hexdigest()], f)
        os.replace(tmp, folder / _MARK)
        tmp = None
    except OSError:
        pass
    finally:
        if tmp:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def recover_voice(root: Path, scope: str, provider: str, texts: set[str]):
    found = {}
    if not scope or not provider or not texts or not root.is_dir():
        return found
    try:
        entries = sorted((p for p in root.iterdir() if len(p.name) == 20 and
                         all(c in "0123456789abcdef" for c in p.name) and
                         not p.is_symlink() and p.is_dir()),
                         key=lambda p: p.stat().st_mtime_ns, reverse=True)
    except OSError:
        return found
    remaining = 3
    for directory in entries[:64]:
        try:
            marker = _read(directory / _MARK, 256)
            if not marker:
                continue
            record = json.loads(marker)
            if not isinstance(record, list) or len(record) != 2 or record[0] != scope:
                continue
            if remaining <= 0:
                break
            remaining -= 1
            raw = _read(directory / "voice.ts", _LIMIT)
            if not raw or hashlib.sha256(raw).hexdigest() != record[1]:
                continue
            for clip in clips_from_voice_module(raw.decode("utf-8")).values():
                if (clip.text not in texts or clip.text in found or not clip.audio or
                        clip.frames <= 0 or not clip.captions or
                        any(not 0 <= at < clip.frames for at, _ in clip.captions)):
                    continue
                clip.source = provider
                found[clip.text] = clip
            if len(found) == len(texts):
                break
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            continue
    return found
