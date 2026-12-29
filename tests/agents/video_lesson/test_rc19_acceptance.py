"""Offline board acceptance cases. Grade bands label the fixtures, not learner profiles."""
import pytest

from deeptutor.agents.video_lesson.runtime import _board_snippet


@pytest.mark.parametrize("band,title,block,expected,excluded", [
    ("primary_high","三角形面积",{"type":"geometry"},"三角形面积推导","中位线验证"),
    ("primary_high","圆的面积",{"type":"geometry","circles":[{}]},"扇形重排","三角形面积推导"),
    ("primary_high","梯形周长",{"type":"geometry"},"geometry","areaLab"),
    ("junior","三角形中位线",{"type":"geometry"},"三角形中位线","三角形面积推导"),
    ("junior","三角形中线",{"type":"geometry"},"geometry","三角形中位线"),
    ("junior","杠杆平衡",{"type":"flow"},"右臂多长才平衡","配平成功"),
    ("junior","水的生成",{"type":"chemEq","left":["H2","O2"],"right":["H2O"]},"原子守恒","面积推导"),
    ("junior","动物细胞",{"type":"labeled","parts":[{"label":"细胞核"},{"label":"线粒体"}]},"有氧呼吸","配平成功"),
    ("senior_high","氮氢守恒",{"type":"chemEq","left":["N₂","H₂"],"right":["NH₃"]},"氮与氢","扇形重排"),
    ("senior_high","椭圆面积",{"type":"geometry"},"geometry","扇形重排"),
])
def test_board_matching(band,title,block,expected,excluded):
    spec = {"title":title,"scenes":[{"heading":title,"blocks":[block]}]}
    page = _board_snippet(spec, [{"start":0}])
    payload = page.split("const frames = ",1)[1].split(";\n const $",1)[0]
    assert expected in payload and excluded not in payload, band
