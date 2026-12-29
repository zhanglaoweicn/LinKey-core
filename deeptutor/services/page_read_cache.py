"""Scoped read results only. Jobs and paper archives remain independent."""
from collections import OrderedDict
from hashlib import sha256
import json
from threading import RLock
from time import monotonic


class PageCache:
    def __init__(self, limit=32, budget=64*1024*1024, ttl=1800):
        self.limit, self.budget, self.ttl = limit, budget, ttl
        self._lock = RLock()
        self._items = OrderedDict()
        self._epoch = 0

    def _expire(self):
        now = monotonic()
        for key, (until, _) in list(self._items.items()):
            if until <= now:
                del self._items[key]

    def lookup(self, owner, image, settings, refresh=False):
        digest = sha256(image.encode()).hexdigest()
        key = owner, digest, json.dumps(settings, sort_keys=True, ensure_ascii=False)
        with self._lock:
            self._expire()
            item = self._items.get(key)
            ticket = (key, self._epoch)
            if refresh or not item:
                return ticket, None
            self._items.move_to_end(key)
            return ticket, json.loads(item[1])

    def store(self, ticket, result):
        if not result.get("ok") or not result.get("problems"):
            return
        key, epoch = ticket
        try:
            data = json.dumps(result, ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, TypeError, RecursionError):
            return
        if len(data)>self.budget:
            return
        with self._lock:
            if epoch != self._epoch:
                return
            self._expire()
            self._items[key] = monotonic()+self.ttl, data
            self._items.move_to_end(key)
            while (len(self._items)>self.limit or
                   sum(len(v[1]) for v in self._items.values())>self.budget):
                self._items.popitem(last=False)

    def manage(self, owner, clear=False):
        with self._lock:
            self._expire()
            keys = [k for k in self._items if k[0]==owner]
            if clear:
                self._epoch += 1  # Reject pre-clear writes, including pending misses.
                for k in keys:
                    del self._items[k]
                keys = []
            return {"ok":True, "pages":len(keys),
                    "bytes":sum(len(self._items[k][1]) for k in keys), "ttl":self.ttl}


def read_owner(child):
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.workspace.context import current_workspace_id
    return (str(get_path_service().user_data_dir.resolve()), current_workspace_id(),
            str(child or "default").strip() or "default")


pages = PageCache()
