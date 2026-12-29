"""混合单位题框回归（2026-12-09 真机）。

读题模型偶发在同一个 bbox 数组里混用 0–1000 栅格与 0–1 归一化
（真机样例：``[0, 0.728, 1000, 0.272]`` —— x/w 是栅格、y/h 是归一化）。
整组判单位会把 0.728 当成栅格 0.07%，框高度裁到 0 → 画布显示
"没识别到"。归一化必须按分量判。
"""

from deeptutor.api.routers.homework import _bbox01, _bbox_dict01, _bbox_unit_fix
from deeptutor.agents.homework_reader.homework_reader_agent import _to_xywh
from deeptutor.agents.homework_reader.figure_boxes import _normalize_box

MIXED = [0.0, 0.728, 1000.0, 0.272]  # 真机坏例：x/w 栅格、y/h 归一化
GRID = [0.0, 80.0, 500.0, 200.0]  # 纯 0–1000 栅格
NORM = [0.1, 0.5, 0.8, 0.22]  # 纯 0–1 归一化
GRID_AS_LIST = [0, 728, 1000, 272]  # 纯栅格（y/h 也是大值）


def test_unit_fix_mixed_components():
    assert _bbox_unit_fix(MIXED) == [0.0, 0.728, 1.0, 0.272]
    assert _bbox_unit_fix(GRID) == [0.0, 0.08, 0.5, 0.2]
    assert _bbox_unit_fix(NORM) == NORM


def test_bbox01_keeps_mixed_box_alive():
    box = _bbox01(MIXED)
    assert box == [0.0, 0.728, 1.0, 0.272]
    # 高度不再是 0.000272（旧实现整组除 1000 后被裁成 None）
    assert box[3] > 0.1


def test_bbox01_grid_and_norm_inputs():
    assert _bbox01(GRID) == [0.0, 0.08, 0.5, 0.2]
    assert _bbox01(NORM) == NORM
    assert _bbox01(GRID_AS_LIST) == [0.0, 0.728, 1.0, 0.272]


def test_bbox_dict01_mixed():
    d = _bbox_dict01({"x": 0, "y": 0.728, "w": 1000, "h": 0.272})
    assert d == {"x": 0.0, "y": 0.728, "w": 1.0, "h": 0.272}


def test_to_xywh_dict_mixed_units():
    assert _to_xywh({"x": 0, "y": 0.728, "w": 1000, "h": 0.272}) == [0.0, 0.728, 1.0, 0.272]


def test_normalize_box_mixed_units():
    # _normalize_box 输出 (x0, y0, x1, y1)
    box = _normalize_box(MIXED)
    assert box is not None
    x0, y0, x1, y1 = box
    assert y0 > 0.5 and y1 > y0  # 旧实现会把 y 缩到 0.0007 附近、框画不出来


def test_refine_split_accepts_mixed_split_box():
    """_refine_bboxes_with_split 写回前统一单位：混合单位不再写进会话。"""
    # 通过公开路由层函数验证：正常题号匹配路径
    problems = [{"question_text": "7. 如图所示", "bbox": [0.1, 0.5, 0.8, 0.22]}]
    split = [{"brief": "7. 如图所示", "bbox": {"x": 0, "y": 728, "w": 1000, "h": 272}}]
    from deeptutor.api.routers.homework import _refine_bboxes_with_split

    refined = _refine_bboxes_with_split(problems, split)
    assert refined == 1
    assert problems[0]["bbox"] == [0.0, 0.728, 1.0, 0.272]


def test_rc49_grid_edges_and_multicolumn():
    from deeptutor.api.routers.homework import _bboxes_need_refine
    assert _bbox01([1, 1, 400, 120]) == [0.001, 0.001, 0.4, 0.12]
    assert _to_xywh(dict(x=1,y=1,w=400,h=120)) == [0.001,0.001,0.4,0.12]
    assert _to_xywh(dict(x=-0.1,y=-0.1,w=0.4,h=0.3)) == [0,0,0.3,0.2]
    assert _bbox01([-200,20,100,200]) is None
    assert _bbox01([float("nan"),20,100,200]) is None
    columns = [{"bbox":[x,y,420,180]} for x in (30,540) for y in (40,300,560)]
    assert not _bboxes_need_refine(columns)
    assert not _bboxes_need_refine([columns[i] for i in (0,3,1,4,2,5)])
    assert _bboxes_need_refine([columns[0],columns[3],columns[0]])
