import json
from deeptutor.services import teaching_plan as tp


def test_review_contract(monkeypatch, tmp_path):
    from deeptutor.services.knowledge_cards import store
    monkeypatch.setattr(store, "_resolve_knowledge_subdir", lambda *a: tmp_path)
    (tmp_path / "index.json").write_text(json.dumps({"points":[{"id":"x","chapter":"地球 · 经线","book_label":"湘教版","section":"经线"}]}))
    card = {"id":"x","diagnostic":{"prompt":"问题","response_levels":{"full":"解释"},
            "error_patterns":[{"pattern":"混淆","next_move":"对比","reteach_prerequisite_id":"y"}]},
            "example_problems":[{"question":"问题"},{"question":"迁移"}]}
    result = tp._review_card(card, [], None)
    assert result["location"] == "湘教版 · 地球 · 经线"
    assert result["transfer"] == "迁移"
    assert result["errors"][0]["prerequisite"] == ""
    related = [{"id":"y","name":"纬线","relation":"prerequisite"}]
    assert tp._review_card(card, related, None)["errors"][0]["prerequisite"] == "纬线"
    assert tp._review_card({}, [], None) is None


def test_no_unreviewed(monkeypatch):
    from deeptutor.services import curriculum_context as cc
    monkeypatch.setattr(cc,"prerequisites_of",lambda *a, **kw:[{"id":"z","review":"seed"}])
    monkeypatch.setattr(cc,"successors_of",lambda *a, **kw:[])
    assert not tp._related_ids("x", {"prerequisites":["z"]})


def test_heading(monkeypatch):
    from deeptutor.services.knowledge_cards import store
    card = {"subject": "geography", "title": "一带一路倡议：读图"}
    monkeypatch.setattr(store, "list_cards", lambda: [card])
    assert tp._card_for_question("一带一路倡议", "geography") == card
