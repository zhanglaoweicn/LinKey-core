"""Interactive biology diagrams derived from the recognized question."""
import re


def counts(text):
    if "有丝分裂后期" not in text or "减数分裂" in text:
        return
    m = re.search(r"(?<!\d)([2-8])\s*[nN]\s*[=＝]\s*(\d{1,3})(?!\d)", text)
    if m:
        p, n = map(int, m.groups())
        if n >= p and not n % p:
            return p, n


def topic(text):
    if counts(text):
        return "sxp-biology-95b533a6cb7f"
    if "自由扩散" in text and "水" in text and ("进出细胞" in text or "水通道" in text):
        return "biology-s011"
    return ""


def practice(text, scenes):
    if not scenes or any(s.get("checkpoint") for s in scenes):
        return
    if counts(text):
        p, n = counts(text)
        task = dict(question=f"原细胞有 {n} 条染色体，着丝粒分裂后、胞质分裂前，整个细胞有多少条染色体？",
                    options=[str(n), str(n*2), str(n//p), str(4*n)], answer=1,
                    hint="此时还没有分成两个细胞。", explain=f"姐妹染色单体分开，各成为一条染色体，整个细胞有 {n} × 2 = {2*n} 条。")
    elif topic(text) == "biology-s011":
        task = dict(question="水通过水通道蛋白顺水势梯度跨膜属于哪种运输？",
                    options=["主动运输", "自由扩散", "协助扩散"], answer=2,
                    hint="看是否需要膜蛋白。", explain="借助通道蛋白且不消耗代谢能，属于协助扩散。")
    else:
        return
    scenes[len(scenes)//2]["checkpoint"] = task


def render(text):
    if not topic(text):
        return
    if counts(text):
        p, n = counts(text)
        title = "有丝分裂 · 观察一个细胞"
        labels = ["中期", "后期"]
        captions = [f"{p} 组 · {n} 条染色体 · {2*n} 条染色单体",
                    f"{p*2} 组 · {n*2} 条染色体 · 0 条染色单体"]
        note = f"每个符号代表一组（{n//p} 条）。着丝粒分裂后，两极各有 {p} 组，胞质还没分开。"
        base = '<ellipse cx="320" cy="134" rx="290" ry="125" fill="#ecf8f6" stroke="#178375" stroke-width="3"/>'
        layers = ["", ""]
        for i in range(p):
            y = 40 + (i+.5)*188/p
            color = ["#1469bb", "#b25224"][i%2]
            for k, shape in enumerate(("M309 -9l22 18m0 -18l-22 18", "M205 -9l-12 9 12 9M435 -9l12 9 -12 9")):
                layers[k] += f'<path transform="translate(0 {y})" d="{shape}" stroke="{color}" stroke-width="5" stroke-linecap="round" fill="none"/>'
    else:
        title = "水如何通过细胞膜"
        labels = ["自由扩散", "协助扩散"]
        captions = ["少量水分子可直接穿过脂质双层。", "水分子也可借助水通道蛋白通过。"]
        note = "两种方式都属于被动运输。箭头表示水的净移动方向，图中上方水势较高。"
        base = '<rect x="20" y="95" width="600" height="80" fill="#fff1cd"/>'
        for x in range(32,620,24):
            if 380 < x < 495:
                continue
            base += f'<path d="M{x} 98v74" stroke="#cc9341" stroke-width="5"/>'
            for y in (95,175):
                base += f'<circle cx="{x}" cy="{y}" r="10" fill="#158579"/>'
        for x in (380,458):
            base += f'<rect x="{x}" y="73" width="33" height="124" rx="16" fill="#7254af"/>'
        base += '<text x="370" y="232">水通道蛋白</text><text x="22" y="47">细胞外</text><text x="22" y="232">细胞内</text>'
        layers = [f'<circle cx="{x}" cy="32" r="13" fill="#2283c0"/><path transform="translate({x} 60)" d="M0 0v142m-12 -14l12 14 12 -14" fill="none" stroke="#075cba" stroke-width="6"/>' for x in (200,435)]
    return (f"""<!doctype html><html lang="zh"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{margin:16px;color:#183855;font:16px/1.6 sans-serif}}svg{{display:block;width:100%;max-height:40vh}}button{{padding:8px 14px;border:1px solid #aac2d6;background:white;border-radius:8px;color:#145091;cursor:pointer}}button[aria-pressed=true]{{background:#145091;color:white}}p{{font-weight:bold}}</style></head>
<body><strong>{title}</strong><svg viewBox="0 0 640 268" role="img" aria-label="{title}">{base}<g id="a">{layers[0]}</g><g id="b" style="display:none">{layers[1]}</g></svg>
<button onclick="show(0)" aria-pressed="true">{labels[0]}</button> <button onclick="show(1)" aria-pressed="false">{labels[1]}</button> <button id="reset" onclick="show(0)">重置</button>
<p aria-live="polite">{captions[0]}</p>{note}
<script>function show(i){{document.querySelector('#a').style.display=i?'none':'';document.querySelector('#b').style.display=i?'':'none';document.querySelector('p').textContent=i?'{captions[1]}':'{captions[0]}';document.querySelectorAll('button').forEach((el,j)=>el.setAttribute('aria-pressed',String(i===j)))}}</script></body></html>""", note, title)
