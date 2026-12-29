import pytest
from deeptutor.agents.video_lesson.film_review import samples, repair_plan


def fixture(motion=True):
    scene = dict(voice="s1", heading="加速度", frames=120,
                 animation=dict(component="incline", links=["board", "motion"] if motion else ["board"]),
                 beats=[dict(atFrames=0, say="末速度是多少？"),
                        dict(atFrames=60, say="一秒末速度为五。" if motion else "十除以二得五。")])
    ids, total = samples([scene])
    assert total == 120 and list(ids) == [30, 51, 90, 111]
    item = dict(scene="s1", frame=90, action="trial_clock" if motion else "substitution", evidence="可见板书")
    return {"scenes":[scene]}, dict(frames={str(k):v for k,v in ids.items()}, findings=[item])


@pytest.mark.parametrize("motion", [True, False])
def test_local_idempotent(motion):
    spec, report = fixture(motion)
    updated, changes = repair_plan(spec, report)
    assert changes == {0:[1]}
    assert updated != spec
    assert updated["scenes"][0]["beats"] == spec["scenes"][0]["beats"]
    assert repair_plan(updated, report) == (updated, {})


@pytest.mark.parametrize("bad", [dict(frame=30),dict(scene="s2"),dict(frame=91),
                                 dict(action="eval"),dict(evidence=""),dict(frame=True)])
def test_no_guessing(bad):
    spec, report = fixture()
    report["findings"][0].update(bad)
    assert repair_plan(spec, report) == (spec, {})


def test_wrong_timeline():
    spec, report = fixture()
    spec["scenes"][0]["frames"] += 5
    with pytest.raises(ValueError):
        repair_plan(spec, report)
