from deeptutor.services.answer_consistency import verify_solution_consistency, _intermediate_error
from deeptutor.services.teaching_policy import build_teaching_policy
from deeptutor.capabilities.solve.subject_playbooks import render_solve_playbook

def test_steps():
    result=verify_solution_consistency("计算总数","$12\\times 3=35$\n答案：36")
    assert not result["ok"] and any("36" in i["message"] for i in result["issues"])
    assert "除数" in _intermediate_error("8÷0=0")
    assert not _intermediate_error("0.1+0.2=0.3\n1/3=0.33")
    assert not _intermediate_error("错误示范\n1+1=3")
    assert not _intermediate_error("近似\n4×5=19")

def test_levels():
    for band,marker in [("primary_low","摆实物"),("primary_high","份数"),("junior","不用导数"),("senior_high","增根")]:
        policy=build_teaching_policy("计算 8+7",subject_hint="math",grade_band=band)
        text=render_solve_playbook(policy)
        assert marker in text and "缺材料" in text
