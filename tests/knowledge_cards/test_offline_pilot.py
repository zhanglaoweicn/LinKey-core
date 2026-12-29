import hashlib
from fastapi import FastAPI
from fastapi.testclient import TestClient
from deeptutor.api.routers.knowledge_cards import router
from deeptutor.services.offline_pilot import LESSONS, catalog


def test_local_pilot():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        items = client.get("/offline-pilot").json()["items"]
        assert items == list(catalog())
        assert len(items) == len(LESSONS) == 3
        for item in items:
            data = client.get("/offline-pilot/"+item["card_id"]).json()["html"]
            assert hashlib.sha256(data.encode()).hexdigest() == item["sha256"]
            assert "default-src 'none'" in data and "fetch(" not in data
            assert item["review"] == "pilot"
        assert client.get("/offline-pilot/unknown").status_code == 404
