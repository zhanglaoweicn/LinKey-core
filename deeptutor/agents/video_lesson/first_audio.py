"""Bounded in-process handoff. No audio bytes in messages, URLs, or extra disk files."""
import secrets
from time import monotonic
from threading import Lock

_lock = Lock()
_slots = {}


def location():
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.workspace.context import current_workspace_id
    return str(get_path_service().user_data_dir.resolve()), str(current_workspace_id() or "")


def publish(scope, child, audio):
    if not child or not isinstance(audio, bytes) or not 0 < len(audio) <= 2_000_000:
        return ""
    with _lock:
        while len(_slots) >= 4:
            _slots.pop(next(iter(_slots)))
        token = secrets.token_hex(24)
        _slots[token] = (scope,child,monotonic()+300,audio)
        return token


def read(token, scope, child):
    with _lock:
        item = _slots.get(token)
        if not item or item[:2] != (scope,child):
            return None
        if item[2] <= monotonic():
            del _slots[token]
            return None
        return item[3]


def revoke(token):
    with _lock:
        _slots.pop(token,None)


class FirstAudio:
    def __init__(self):
        self.token = ""

    def clear(self):
        revoke(self.token)
        self.token = ""

    async def offer(self, stream, child, provider, clip):
        if not clip.audio or not provider or clip.source != provider or self.token:
            return
        try:
            self.token = publish(location(), child, clip.audio)
            if self.token:
                await stream.progress(message="第一幕配音已就绪，可先试听。", source="video_lesson",
                                      stage="render_check",
                                      metadata={"phase":"media", "first_audio":self.token})
        except Exception:
            self.clear()
