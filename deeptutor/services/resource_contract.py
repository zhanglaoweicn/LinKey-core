"""Offline curriculum resource contract v2. No downloading, extraction or execution."""
import base64
import hashlib
import json
import re

ENGINE = (1, 0, 0)
DOMAIN = b"LinKey.Resources/v2\0"
MAX_BYTES = 256 * 1024 * 1024
FIELDS = frozenset("schema id card_id kind subject stage grade textbook chapter title objective version min_engine max_engine_exclusive review files sha256".split())
SLUG = re.compile(r"[a-z][a-z0-9._-]{0,95}")
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}")
FILE = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\.(?:html|json|mp3|webp|png|jpg|vtt)")
HASH = re.compile(r"[a-f0-9]{64}")


class InvalidResource(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise InvalidResource(reason)


def version(value):
    require(isinstance(value, str) and VERSION.fullmatch(value), "version")
    return tuple(map(int, value.split(".")))


def canonical(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")


def validate(record, files, *, cards, external=False, previous=None):
    require(type(record) is dict and set(record) == FIELDS, "fields")
    require(type(record["schema"]) is int and record["schema"] == 2, "schema")
    for key in FIELDS - {"schema", "files"}:
        value = record[key]
        require(type(value) is str and value.strip() == value and 0 < len(value) <= 300
                and all(c.isprintable() for c in value), key)
    require(SLUG.fullmatch(record["id"]) and SLUG.fullmatch(record["card_id"]), "id")
    require(record["stage"] in ("primary", "junior", "senior"), "stage")
    require(record["kind"] in ("lesson", "experiment", "guided_lab"), "kind")
    require(record["review"] in (("approved",) if external else ("approved", "pilot")), "review")
    ref = cards.get(record["card_id"])
    require(ref and all(record[k] == ref.get(k) for k in ("subject","stage","grade","chapter","textbook")), "curriculum")
    current = version(record["version"])
    require(version(record["min_engine"]) <= ENGINE < version(record["max_engine_exclusive"]), "engine")
    if previous is not None:
        require(all(previous[k] == record[k] for k in ("id","card_id","kind")), "identity")
        require(current > version(previous["version"]), "stale update")
    rows = record["files"]
    require(type(rows) is list and 1 <= len(rows) <= 128 and len(files) == len(rows), "assets")
    seen, total = set(), 0
    for item in rows:
        require(type(item) is dict and set(item) == {"name","size","sha256"}, "file fields")
        name = item["name"]
        require(type(name) is str and FILE.fullmatch(name) and name not in seen, "name")
        require(not re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]",name.split(".")[0]), "reserved")
        seen.add(name)
        data = files.get(name)
        require(type(data) is bytes and type(item["size"]) is int and 0 < len(data) == item["size"], "size")
        total += len(data)
        require(total <= MAX_BYTES, "size limit")
        require(hashlib.sha256(data).hexdigest() == item["sha256"], "digest")
    require(rows[0]["name"] == "index.html" and rows[0]["sha256"] == record["sha256"], "entrypoint")
    return record


def verify_release(raw, signature, files, *, trusted_keys, cards, previous=None):
    """Keys come only from the caller's trusted distribution, never from the package."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    require(type(raw) is bytes and 0 < len(raw) <= 128 * 1024, "manifest limit")
    require(type(signature) is dict and set(signature) == {"key_id", "value"}, "signature fields")
    key_id = signature["key_id"]
    require(type(key_id) is str and key_id in trusted_keys, "untrusted key")
    require(type(signature["value"]) is str and len(signature["value"]) == 88, "signature length")
    try:
        Ed25519PublicKey.from_public_bytes(trusted_keys[key_id]).verify(
            base64.b64decode(signature["value"], validate=True), DOMAIN + raw)
        record = json.loads(raw)
        require(canonical(record) == raw, "non-canonical manifest")
    except (ValueError, InvalidSignature, RecursionError) as exc:
        raise InvalidResource("invalid signed manifest") from exc
    return validate(record, files, cards=cards, external=True, previous=previous)
