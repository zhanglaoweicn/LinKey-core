import base64
from unittest.mock import patch
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from deeptutor.services import offline_pilot as pilot
from deeptutor.services.resource_contract import (DOMAIN, canonical, verify_release, InvalidResource)


def release(change=None, *, tamper=False, unknown=False, previous=None, corrupt=False):
    record, html = pilot.verified("physics-044")
    record["review"] = "approved"
    if change:
        record.update(change)
    private = Ed25519PrivateKey.generate()
    raw = canonical(record)
    signature = {"key_id":"test", "value":base64.b64encode(private.sign(DOMAIN+raw)).decode()}
    public = private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
    if tamper:
        raw = raw.replace(b"physics.lever",b"physics.other")
    data = html.encode()
    return verify_release(raw, signature, {"index.html":data if not corrupt else b"x"+data[1:]},
                          trusted_keys={} if unknown else {"test":public},
                          cards=pilot.CARDS, previous=previous)


def test_signed_update():
    record = release()
    assert record["id"]=="physics.lever"
    assert release({"version":"1.2.0"},previous=record)["version"]=="1.2.0"
    with pytest.raises(InvalidResource):
        release(previous=record)
    with pytest.raises(InvalidResource):
        release({"id":"other","version":"1.2.0"},previous=record)


@pytest.mark.parametrize("change", [
    {"review":"pilot"}, {"review":"draft"}, {"schema":3}, {"version":"1.0"},
    {"min_engine":"1.1.0"}, {"max_engine_exclusive":"1.0.0"},
    {"chapter":"其他章"}, {"subject":"chemistry"}, {"card_id":"unknown"},
    {"stage":"primary"}, {"objective":""}, {"files":[]}, {"unknown":"field"},
    {"files":[{"name":"../index.html","size":1,"sha256":"0"*64}]},
])
def test_reject_even_if_signed(change):
    with pytest.raises(InvalidResource):
        release(change)


@pytest.mark.parametrize("kwargs",[{"tamper":True},{"unknown":True},{"corrupt":True}])
def test_bad_provenance(kwargs):
    with pytest.raises(InvalidResource):
        release(**kwargs)


def test_one_corrupt_pilot_is_isolated():
    with patch.dict(pilot.PINS,{"physics-044":"0"*64}):
        with pytest.raises(InvalidResource):
            pilot.verified("physics-044")
        assert [x["card_id"] for x in pilot.catalog()] == ["physics-045","physics-055"]
