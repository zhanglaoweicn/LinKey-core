"""Local, replaceable copies of the pinned pilot bundles. No arbitrary ZIP extraction."""
import hashlib
import io
import os
import tempfile
import zipfile
from .offline_pilot import LESSONS, verified
from .resource_contract import canonical

LIMIT = 2 * 1024 * 1024


def target(key):
    from .workspace.context import current_workspace_id
    from .path_service import get_path_service
    if key not in LESSONS:
        raise ValueError("unknown lesson")
    scope = hashlib.sha256(current_workspace_id().encode()).hexdigest()
    return get_path_service().user_data_dir / "offline-pilot" / scope / (key + ".linkey.zip")


def bundle(key):
    record, html = verified(key)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, data in [("manifest.json", canonical(record)), ("index.html", html.encode())]:
            info = zipfile.ZipInfo(name)
            info.create_system = 0
            archive.writestr(info, data)
    return buf.getvalue()


def install(key, data):
    if len(data) > LIMIT or data != bundle(key):
        raise ValueError("untrusted bundle")
    path = target(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = type(path)(f.name)
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read(key):
    path = target(key)
    if path.is_symlink() or not path.is_file():
        raise OSError("no cache")
    with path.open("rb") as f:
        return f.read(LIMIT + 1)


def status():
    result = {}
    for key in LESSONS:
        try:
            size = target(key).stat().st_size
            result[key] = {"size": size, "valid": size <= LIMIT and read(key) == bundle(key)}
        except (OSError, ValueError):
            continue
    return result


def playback(key):
    record, html = verified(key)
    try:
        raw = read(key)
        if raw == bundle(key):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                html = archive.read("index.html").decode()
    except OSError:
        pass
    return record, html
