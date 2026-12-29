"""Validate a LinKey v2 learning archive and restore to a NEW directory only."""
import argparse
import json
from pathlib import Path
import re
import tempfile
import zipfile

_ALLOWED = re.compile(
    r"data/homework_sessions/[0-9a-f]{12}\.json|practice/events\.jsonl|"
    r"mistakes/(?:mistakes\.json|[\w-]+\.(?:png|jpe?g|webp))", re.I)


def restore(archive: Path, destination: Path):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(
            dir=destination.parent) as temp:
        files = z.infolist()
        if len(files) > 50000 or sum(i.file_size for i in files) > 2**31:
            raise ValueError("Archive exceeds recovery limits")
        manifest = "LinKey-backup/manifest.json"
        if z.getinfo(manifest).file_size > 65536:
            raise ValueError("Oversized manifest")
        meta = json.loads(z.read(manifest))
        if (meta.get("app"), meta.get("format"), meta.get("files")) != (
                "LinKey", 2, len(files)-1) or len(files) < 2:
            raise ValueError("Invalid archive")
        seen = set()
        stage = Path(temp)/"restored"
        for info in files:
            name = info.filename
            if name.casefold() in seen or not name.startswith("LinKey-backup/"):
                raise ValueError("Invalid or duplicate path")
            seen.add(name.casefold())
            if name == manifest:
                continue
            rel = name.removeprefix("LinKey-backup/")
            target = stage / rel
            if (not _ALLOWED.fullmatch(rel) or info.file_size > 128*1024**2
                    or re.fullmatch("con|prn|nul|aux|com[0-9]|lpt[0-9]",target.stem,re.I)):
                raise ValueError("Unexpected file")
            data = z.read(info)
            if rel.lower().endswith(".json"):
                key = "reads" if rel.startswith("data/") else "mistakes"
                if not isinstance(json.loads(data).get(key), list):
                    raise ValueError("Invalid learning record")
            elif rel.endswith(".jsonl"):
                for line in data.splitlines():
                    if line.strip() and "kind" not in json.loads(line):
                        raise ValueError("Invalid event")
            elif not (data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"))
                      or data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
                raise ValueError("Invalid snapshot")
            target.parent.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as out:
                out.write(data)
        stage.rename(destination)
        return len(files)-1


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("destination", type=Path)
    args = cli.parse_args()
    print("Restored files:", restore(args.archive, args.destination))
