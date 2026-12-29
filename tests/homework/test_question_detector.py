"""Question-box detector selection heuristics and letterbox geometry."""

from __future__ import annotations

from deeptutor.agents.homework_reader.question_detector import (
    INPUT_SIZE,
    detect_questions,
    letterbox_geometry,
    select_best_question,
)


def test_letterbox_geometry_preserves_aspect_and_centers() -> None:
    geo = letterbox_geometry(1600, 1200)
    assert geo["scale"] == 0.8
    assert geo["pad_x"] == 0
    assert geo["pad_y"] == (INPUT_SIZE - 1200 * 0.8) / 2


def test_select_best_question_maps_letterbox_coordinates_to_original() -> None:
    # 1600x1200 -> scale 0.8, pad_y 160. A box covering x 160..1280, y 280..920
    # in the 1280 canvas maps to x 0.125..1.0, y 0.125..0.7917.
    rows = [[160, 280, 1280, 920, 0.9, 0.0]]
    best = select_best_question(rows, 1600, 1200)
    assert best is not None
    assert best["bbox"] == [0.125, 0.125, 1.0, 0.792]
    assert best["score"] == 0.9


def test_select_best_rejects_low_score_wrong_class_and_tiny_boxes() -> None:
    rows = [
        [100, 100, 1100, 1000, 0.05, 0.0],   # score < 0.08
        [100, 100, 1100, 1000, 0.9, 1.0],    # class != 0
        [100, 100, 180, 800, 0.9, 0.0],      # width < 8% of 1280
        [100, 100, 900, 130, 0.9, 0.0],      # height < 4% of 1280
    ]
    assert select_best_question(rows, 1280, 1280) is None


def test_select_best_prefers_centred_not_oversized_box() -> None:
    # Left-edge tiny-ish high-score box vs centred balanced box.
    rows = [
        [0, 0, 700, 700, 0.90, 0.0],        # large but off-centre / oversized
        [300, 300, 980, 980, 0.85, 0.0],    # centred, reasonable area
    ]
    best = select_best_question(rows, 1280, 1280)
    assert best is not None
    assert best["score"] == 0.85
    assert best["bbox"][0] > 0.2


def test_detect_questions_is_graceful_without_model(monkeypatch) -> None:
    monkeypatch.delenv("DEEPTUTOR_QUESTION_ONNX", raising=False)
    result = detect_questions("data:image/jpeg;base64,AAAA")
    assert result["ok"] is False
    assert result["available"] is False
    assert "DEEPTUTOR_QUESTION_ONNX" in result["error"]
