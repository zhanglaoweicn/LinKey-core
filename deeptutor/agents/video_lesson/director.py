"""Local storyboard guidance and measurable presentation checks."""
import re

# Alternatives are supported scene-spec block names, not new renderer types.
_PLANS = (
    (r"地形雨|迎风坡|背风坡|雨影区", "flow", "讲解地形雨时用一幕单独的四步 flow，标题依次为暖湿气流遇山地、沿迎风坡抬升、冷却凝结致雨、背风坡下沉增温。四拍各聚焦一步，旁白按顺序点明迎风坡、凝结、降雨、背风坡下沉，最后比较两侧降水。"),
    (r"配平|质量守恒|原子守恒|反应物|生成物", "chemEq", "先逐句点名反应物与生成物，每句只指一个物质，再比较两侧原子数。预测改动系数的影响，纠正改下标的误解"),
    (r"错因|纠错|错题|易错", "card/flow", "分开呈现错误示范与纠正，第一幕标明错误示范并停下来找错，第二幕只改第一个错误，末幕用变式检验"),
    (r"杠杆|滑轮|串联|并联|电路", "force/circuit", "先展示初态，预测后只改变一个条件，比较前后读数"),
    (r"辅助线|三角形|四边形|圆周角|相似形", "geometry", "先给已知条件，再逐笔补辅助线。旁白明确说出线段端点字母，最后比较对应边并推导"),
    (r"函数图像|抛物线|一次函数|二次函数", "plot", "先定位关键点，再变化参数，核对坐标"),
    (r"解方程|公式推导|因式分解", "formula", "同一幕用二至三个独立 formula 块逐行变形，每行用一个 beat 对准对应旁白，指出等式两边做了什么，最后代回验证"),
    (r"遗传系谱|家系图", "pedigree", "先辨认图例，再按亲代与子代分析"),
    (r"细胞|器官|叶片结构|消化系统|心脏结构", "labeled", "整体定位后逐一指认结构，联系结构与功能"),
    (r"分子结构|原子结构|共价键|氧分子|水分子", "particle", "区分原子和分子，核对元素、数目与键级"),
    (r"化学方程式|化学反应|化学实验", "chemEq/flow", "区分实验现象与反应解释，核对守恒"),
    (r"中国地图|长江|黄河|京沪|中国地形", "chinaMap", "先定位地名，再依次标出节点，路线按实际方向绘制"),
    (r"地貌|地形剖面|水循环", "labeled/flow", "区分空间结构和过程，按顺序解释变化"),
    (r"人物关系|人物谱系", "tree", "仅用树表达有层级的关系，非层级关系改用表格"),
    (r"时间轴|历史事件|辛亥革命|五四运动", "timeline", "按年代定位，讲解顺序不改变事件年份"),
    (r"柱状图|折线图|统计图", "chart", "先读单位和横纵轴，再比较数据"),
)


def storyboard_guidance(question, policy):
    if re.search(r"只用文字|不要画图|纯文字", question):
        return ""
    plans = [f"{kind}：{tip}" for pattern, kind, tip in _PLANS if re.search(pattern, question)]
    if not plans:
        return ""
    lines = ["分镜建议（以原题、学段和允许的图元为准，选择适用项）：", *plans[:2],
             "在关键变化前用 checkpoint 提问，反馈指出常见错因和纠正依据，之后再展示结果。末幕用一句话总结可迁移的方法。"]
    if policy.image_allowed and policy.subject in {"biology", "geography", "chemistry"}:
        lines.append("图片额度优先用于难以矢量表达的结构或实验现象，复用原题图。地图坐标、公式、文字标签与化学键交由图元绘制。")
    return "\n".join(lines)


def visual_conflicts(spec):
    """Only flag direct positive assertions tied to one displayed entity."""
    lines = {n.get("id"): str(n.get("text") or "") for n in spec.get("narration") or [] if isinstance(n, dict)}
    issues = []
    for i, scene in enumerate(spec.get("scenes") or []):
        if not isinstance(scene, dict):
            continue
        voice = lines.get(scene.get("voice"), "")
        if re.search("错解|易错|反例|误区|纠错", str(scene.get("heading"))):
            continue
        blocks = scene.get("blocks") or []
        for j, block in enumerate(blocks):
            if not isinstance(block, dict):
                continue
            def flag(code, message):
                issues.append(dict(code=code, severity="error", path=f"scenes[{i}].blocks[{j}]", message=f"第{i+1}幕：{message}，请对照题目核实图和讲稿。"))
            if block.get("type") == "timeline":
                events = block.get("events") or []
                for event in events:
                    label, year = event.get("label"), event.get("year")
                    if not label or type(year) is not int or year < 1 or sum(e.get("label")==label for e in events)!=1:
                        continue
                    match = re.search(r"(?:^|[。！；])\s*" + re.escape(label) + r"(?:发生于|发生在|始于|开始于)([1-9]\d{2,3})年[。！；]", voice)
                    if match and int(match[1]) != year:
                        flag("event-year-conflict", f"{label}的图示年份{year}与讲稿{match[1]}不一致")
            if block.get("type") == "particle" and len(blocks)==1:
                atoms = block.get("atoms") or []
                bonds = block.get("bonds") or []
                if len(atoms)!=2 or len(bonds)!=1 or bonds[0].get("dashed"):
                    continue
                match = re.search(r"(?:^|[。！；])\s*图中两个原子之间(?:是|为)(单键|双键|三键)[。！；]", voice)
                if match and bonds[0].get("order", 1) != ("单键","双键","三键").index(match[1])+1:
                    flag("bond-order-conflict", "键线数与讲稿中的键级不一致")
    return issues


def presentation_report(spec, rows):
    scenes = spec.get("scenes") or []
    issues = visual_conflicts(spec)
    items = []
    for scene, row in zip(scenes, rows):
        blocks = scene.get("blocks") or []
        checks = dict(row["checks"])
        if any(b.get("type") in {"tree","labeled","particle","timeline","chinaMap"} for b in blocks):
            checks["visual_cues"] = any(b.get("spotSpans") or b.get("partFrames") or b.get("spokenFrames") for b in blocks)
        for block in blocks:
            if block.get("type") == "chemEq":
                terms = (block.get("left") or []) + (block.get("right") or [])
                if sum(len(str(t)) for t in terms) + len(terms)*2 > 52:
                    checks["equation_width"] = False
                if len(blocks)==1 and len(scene.get("beats") or [])>1:
                    checks["visual_cues"] = bool(block.get("spotSpans"))
        if any(d["path"].startswith(f"scenes[{len(items)}].") for d in issues):
            checks["visual_conflict"] = False
        missing = [k for k,v in checks.items() if not v]
        items.append({"scene": row["scene"], "passed": len(checks)-len(missing), "total":len(checks), "review":missing})
    total = sum(r["total"] for r in items)
    return {"scope":"presentation-only", "score":round(100*sum(r["passed"] for r in items)/total) if total else None,
            "scenes":items, "checkpoint_count":sum(bool(s.get("checkpoint")) for s in scenes),
            "conflicts":[d["path"] for d in issues]}
