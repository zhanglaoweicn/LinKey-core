import asyncio
import json

import httpx
import pytest

from deeptutor.agents.video_lesson.illustrate import fill_illustrations
from deeptutor.agents.video_lesson.mp4_export import ExportError, read_source
from deeptutor.services.imagegen.config import ImagegenConfig
from deeptutor.services.teaching_policy import build_teaching_policy, enforce_image_policy


def test_local_export_reads_data_not_programs(tmp_path):
    with pytest.raises(ExportError):
        read_source(tmp_path)
    (tmp_path / "lesson-spec.json").write_text(json.dumps({"scenes":[{"voice":"a"}]}))
    (tmp_path / "voice.ts").write_text('export const VOICE = {}; alert(1)')
    with pytest.raises(ValueError):
        read_source(tmp_path)


@pytest.mark.parametrize("subject,topic,kind", [
    ("biology", "植物细胞的结构示意图，标出细胞核和液泡", "labeled"),
    ("geography", "河流侵蚀形成的峡谷地貌景观", "illustration"),
    ("chemistry", "实验装置中漏斗与烧杯的结构示意图", "labeled"),
])
def test_agentplan_mock_transport(monkeypatch, subject, topic, kind):
    policy = build_teaching_policy(topic, subject_hint=subject)
    block = {"type":kind, "prompt":topic}
    if kind == "labeled":
        block.update(base={"prompt":topic}, parts=[{"label": "液泡" if subject=="biology" else "漏斗", "where":"center"}])
    spec = {"scenes":[{"blocks":[block]}]}
    enforce_image_policy(spec, policy)
    requests = []
    config = ImagegenConfig(model="doubao-seedream-5-0-pro", provider_name="volcengine",
                             base_url="https://mock.invalid/api/plan/v3", api_key="placeholder")
    monkeypatch.setattr("deeptutor.services.config.provider_runtime.resolve_imagegen_runtime_config",
                        lambda **kwargs: config)
    monkeypatch.setattr("deeptutor.services.imagegen.record_generation_usage", lambda **kwargs: None)
    async def fake_post(self, url, **kwargs):
        requests.append((url, kwargs["json"]))
        pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
        return httpx.Response(200, request=httpx.Request("POST", url),json={"data":[{"b64_json":pixel}]})
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    def accept(*args):
        return True, "mock"
    asyncio.run(fill_illustrations(spec, validate=accept, validate_alignment=accept))
    assert len(requests) == 1
    url, body = requests[0]
    assert url.endswith("/api/plan/v3/images/generations")
    assert body["model"] == config.model and "size" not in body
    assert topic in body["prompt"]
    assert block.get("base",block)["src"].startswith("data:image/png")
