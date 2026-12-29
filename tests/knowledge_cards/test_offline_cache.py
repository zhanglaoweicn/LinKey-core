import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from deeptutor.services import offline_cache as cache
from deeptutor.api.routers.knowledge_cards import router


@pytest.mark.parametrize("key", list(cache.LESSONS))
def test_offline_lifecycle(tmp_path, monkeypatch, key):
    monkeypatch.setattr(cache, "target", lambda k: tmp_path / k)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    root = "/offline-pilot"
    path = root + "/cache/" + key
    raw = client.get(root + "/package/" + key).content
    assert raw.startswith(b"PK")
    assert client.post(path, content=raw).json()["cache"][key]["valid"]
    for bad in (raw[:-1], raw + b"!", cache.bundle(next(k for k in cache.LESSONS if k != key))):
        assert client.post(path, content=bad).status_code == 422
    assert client.post(path, content=b"x" * (cache.LIMIT + 1)).status_code == 413
    assert cache.read(key) == raw
    expected = client.get(root + "/" + key).json()["html"]
    assert "记录读数" in expected
    cache.target(key).write_bytes(b"bad")
    assert not client.get(root).json()["cache"][key]["valid"]
    assert client.get(root + "/" + key).json()["html"] == expected
    assert client.post(path, content=raw).json()["cache"][key]["valid"]
    assert client.delete(path).json()["cache"] == {}
    assert client.get(root + "/" + key).json()["html"] == expected
    assert client.delete(root + "/cache/bad").status_code == 404
