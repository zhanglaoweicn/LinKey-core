"""Re-index approved illustrations already present in the lesson source."""
import base64
import hashlib
import json
from pathlib import Path
from .illustrate import _blocks_of, _picture_key, _sniff
from .voice_reuse import _read

_MARK = "illustration-index-v1.json"


def profile():
    try:
        from deeptutor.services.config.provider_runtime import resolve_imagegen_runtime_config
        from .question_figure import vision_llm_config
        config = resolve_imagegen_runtime_config()
        reviewer = vision_llm_config(None)
        if not reviewer or not reviewer.model or not config.model:
            return ""
        fields = ("model","provider_name","adapter","size","quality","style",
                  "response_format","base_url","api_version")
        return digest([getattr(config,k,None) for k in fields] +
                      [reviewer.model, getattr(reviewer,"base_url",None)])
    except Exception:
        return ""


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False).encode()).hexdigest()


def scope(child,space,language,grade,subject,revision,question,figure):
    if not child or not revision or subject not in {"biology","geography","chemistry"}:
        return ""
    return digest(["checked-illustration-v1",child,space,language,grade,subject,revision,question,figure])


def _images(data,language):
    spec = json.loads(data)
    if not isinstance(spec,dict):
        return
    for kind,_,_,block in _blocks_of(spec):
        uri = (block["base"] if kind=="labeled" else block).get("src")
        if isinstance(uri,str) and uri.startswith(("data:image/png;base64,","data:image/jpeg;base64,","data:image/webp;base64,")):
            yield _picture_key(block,language),uri


def index(folder,key,language,accepted):
    if not key or not accepted:
        return
    try:
        source = _read(folder/"lesson-spec.json",24*1024*1024)
        keys = [k for k,uri in _images(source,language) if accepted.get(k)==uri]
        if keys:
            (folder/_MARK).write_text(json.dumps([key,hashlib.sha256(source).hexdigest(),keys]),encoding="ascii")
    except (ValueError,TypeError,OSError,KeyError,AttributeError,RecursionError):
        return


def recover(root,key,language,wanted,limit):
    result = {}
    if not key or not wanted or limit<=0:
        return result
    try:
        entries = sorted((p for p in root.iterdir() if len(p.name)==20 and
                         all(c in "0123456789abcdef" for c in p.name) and
                         p.is_dir() and not p.is_symlink()),key=lambda p:p.stat().st_mtime_ns,reverse=True)
    except OSError:
        return result
    remaining = 2
    for folder in entries[:64]:
        try:
            marker = _read(folder/_MARK,8192)
            if not marker:
                continue
            scope_key,checksum,keys = json.loads(marker)
            if scope_key!=key or not isinstance(keys,list):
                continue
            if not remaining:
                break
            remaining -= 1
            data = _read(folder/"lesson-spec.json",24*1024*1024)
            if not data or hashlib.sha256(data).hexdigest()!=checksum:
                continue
            for k,uri in _images(data,language):
                if k in keys and k in wanted and k not in result:
                    prefix,body = uri.split(",",1)
                    raw = base64.b64decode(body,validate=True)
                    if prefix=="data:"+_sniff(raw)+";base64":
                        result[k]=uri
                        if len(result)>=limit or len(result)==len(wanted):
                            return result
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
            continue
    return result
