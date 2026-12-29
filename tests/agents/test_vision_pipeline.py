"""统一视觉网关测试（vision_pipeline）。

覆盖三件事，都不发网络请求：
1. 入口 → 通道解析（凭据 / 入口级开关 / 全局旧开关）
2. 矫正策略（off / always / auto）
3. LEGACY 短路：预处理与 OCR 参考必须一毛不拔（改造前行为一字不差）
"""

import asyncio

from deeptutor.agents.homework_reader.vision_pipeline import (
    ENTRIES,
    Prepared,
    ocr_reference_text,
    prepare_for_vision,
    prepare_image,
    resolve_entry_channel,
    should_straighten,
)

_CFG = {"api_key": "ak", "secret_key": "sk"}
#: 假图：尺寸解不出（(0,0)）→ auto 策略下判定为"不需要矫正"，测试不触网
_IMG = "data:image/jpeg;base64,/9j/4AAQSkZJRg=="


def _big_jpeg(width: int = 2000, height: int = 1500) -> str:
    """生成一张大尺寸纯白 JPEG 的 data_url（测"拍照图"的尺寸判定，不触网）。"""
    import base64
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buf, format="JPEG", quality=60)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


class TestEntryChannel:
    def test_no_credentials_falls_back_to_legacy(self):
        for entry in ENTRIES:
            assert resolve_entry_channel(entry, {}) == "legacy"

    def test_credentials_make_primary(self):
        for entry in ENTRIES:
            assert resolve_entry_channel(entry, _CFG) == "primary"

    def test_entry_level_legacy_switch(self):
        cfg = {**_CFG, "entries": {"grading": "legacy"}}
        assert resolve_entry_channel("grading", cfg) == "legacy"
        assert resolve_entry_channel("read_paper", cfg) == "primary"

    def test_entry_level_primary_switch(self):
        cfg = {**_CFG, "channel": "vision_llm", "entries": {"read_paper": "primary"}}
        assert resolve_entry_channel("read_paper", cfg) == "primary"
        assert resolve_entry_channel("grading", cfg) == "legacy"

    def test_global_vision_llm_forces_legacy(self):
        cfg = {**_CFG, "channel": "vision_llm"}
        assert resolve_entry_channel("read_paper", cfg) == "legacy"

    def test_bearer_key_alone_is_enough(self):
        assert resolve_entry_channel("read_paper", {"api_key": "bce-v3/ALTAK-a/b"}) == "primary"

    def test_explicit_primary_without_credentials_falls_back_to_legacy(self):
        """旧配置 entries=primary 但 Key 没带过来：直接走视觉模型，不发失败请求。"""
        cfg = {"channel": "baidu_ocr", "entries": {"read_paper": "primary"}}
        assert resolve_entry_channel("read_paper", cfg) == "legacy"

    def test_baidu_channel_without_credentials_falls_back_to_legacy(self):
        assert resolve_entry_channel("read_paper", {"channel": "baidu_ocr"}) == "legacy"


class TestStraightenPolicy:
    def test_off(self):
        assert should_straighten(_IMG, {"straighten": "off"}) is False

    def test_always(self):
        assert should_straighten(_IMG, {"straighten": "always"}) is True

    def test_auto_skips_small_or_unknown_image(self):
        assert should_straighten(_IMG, {"straighten": "auto"}) is False

    def test_auto_only_for_vlm_engine(self):
        """真卷 A/B：矫正让 paper_cut_edu 6→5 题并掺噪声，却让 vlm 1→17 题。"""
        image = _big_jpeg()
        assert should_straighten(
            image, {"straighten": "auto", "engine": "paper_cut_edu"}
        ) is False
        assert should_straighten(
            image, {"straighten": "auto", "engine": "paper_cut_vlm"}
        ) is True

    def test_auto_for_vision_model_ignores_engine(self):
        """grading / geometry 的识别者是视觉模型，不看 OCR 引擎这一层。"""
        assert should_straighten(_big_jpeg(), {"straighten": "auto"},
                                 for_vision_model=True) is True


class TestPrepare:
    def test_off_returns_original_without_network(self):
        prepared = asyncio.run(
            prepare_image(_IMG, entry="read_paper", settings={"straighten": "off"})
        )
        assert prepared.straightened is False
        assert prepared.space == "original"
        assert prepared.image == _IMG and prepared.original == _IMG

    def test_legacy_skips_preprocess(self):
        cfg = {**_CFG, "entries": {"grading": "legacy"}, "straighten": "always"}
        prepared = asyncio.run(prepare_for_vision(_IMG, entry="grading", settings=cfg))
        assert prepared.straightened is False
        assert prepared.latency_ms == 0
        assert prepared.image == _IMG

    def test_space_property(self):
        assert Prepared(image="a", original="b", straightened=True).space == "corrected"
        assert Prepared(image="a", original="a").space == "original"


class TestOcrReference:
    def test_legacy_returns_empty_without_calling_ocr(self):
        cfg = {**_CFG, "entries": {"grading": "legacy"}}
        outcome = asyncio.run(
            ocr_reference_text(_IMG, entry="grading", settings=cfg)
        )
        assert outcome.ok is False
        assert outcome.text == ""
        assert "legacy" in outcome.error
