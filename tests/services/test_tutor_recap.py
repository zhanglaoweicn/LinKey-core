from deeptutor.services import curriculum_context as graph


def test_recap_requires_direct_reviewed_evidence(monkeypatch):
    base = dict(id="b", review="human_reviewed", strength="soft", evidence=[{"source":"book"}], depth=1)
    ctx = {"node":{"name":"topic"}, "prerequisites":[
        dict(base, name="optional"), dict(base, name="indirect", depth=2),
        dict(base, name="pending", review="seed"), dict(base, name="missing", evidence=[]),
        dict(base, name="essential", strength="hard")]}
    monkeypatch.setattr(graph, "related_context", lambda *a, **kw: ctx)
    monkeypatch.setattr(graph, "enabled", lambda: True)
    assert "先修诊断" not in graph.format_lesson_kg_context("topic")
    result = graph.format_lesson_kg_context("topic", tutor_recap=True)
    assert result.index("essential") < result.index("optional")
    assert not any(x in result for x in ("indirect", "pending", "missing"))
