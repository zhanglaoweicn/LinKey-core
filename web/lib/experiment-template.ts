/**
 * 新增实验的起步模板（离线单文件 HTML，无外部资源、无网络请求）。
 *
 * 约束来自后端 `validate_figure_html`：UTF-8、4KB–2.5MB、viewport meta、
 * 至少包含 `data-part=` / `data-zh=` / `<button` 互动标记，且不能含
 * fetch / XMLHttpRequest / WebSocket 等联网 API 或外链脚本。
 */
export const EXPERIMENT_HTML_TEMPLATE = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title data-zh="弹簧伸长：拉力越大，伸长越多吗？">弹簧伸长：拉力越大，伸长越多吗？</title>
<style>
:root{--bg:#f7f6f2;--surface:#fff;--stage:#eeece6;--ink:#141618;--text:#2a2e31;--muted:#61676c;--line:#e4e1d9;--line-strong:#cbc7bd;--accent:#d9480f;--accent-soft:#fcebe2;--teal:#1b8a4a;--sans:"PingFang SC","Noto Sans SC","Microsoft YaHei",ui-sans-serif,system-ui,sans-serif;--mono:ui-monospace,Menlo,Consolas,monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.6 var(--sans)}
button{font:600 13px/1.2 var(--sans);color:var(--ink);background:var(--surface);border:1px solid var(--line-strong);border-radius:999px;min-height:34px;padding:0 14px;cursor:pointer}
button:hover{border-color:var(--ink)}
.wrap{max-width:1220px;margin:0 auto;padding:18px 20px 32px}
.lead{margin:0 0 12px;color:var(--muted);font-size:14px}
.layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(280px,330px);gap:16px;align-items:start}
.stage-card,.panel section{border:1px solid var(--line);background:var(--surface);border-radius:18px}
.stage-card{padding:14px;min-width:0}
.stage-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}
.stage-title{font-size:13px;font-weight:700;color:var(--ink)}
.status-pill{font-size:11.5px;font-weight:700;border-radius:999px;padding:3px 10px;background:var(--bg);border:1px solid var(--line);color:var(--muted)}
#stage{display:block;width:100%;height:auto;border-radius:14px;background:var(--stage);border:1px solid var(--line)}
.readout-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:1px;margin-top:12px;border:1px solid var(--line);border-radius:12px;overflow:hidden;background:var(--line)}
.readout{background:var(--surface);padding:9px 11px}
.readout .k{display:block;font-size:11px;color:var(--muted)}
.readout strong{display:block;font:700 18px/1.3 var(--sans);color:var(--ink)}
.panel{display:flex;flex-direction:column;gap:12px}
.panel section{padding:14px 15px}
.panel h2{margin:0 0 8px;font-size:13px;font-weight:700;color:var(--ink)}
.control{display:block;margin-bottom:10px}
.control span.label{display:flex;justify-content:space-between;font-size:12.5px;font-weight:600;color:var(--ink);margin-bottom:4px}
.control output{font:600 12px/1 var(--mono);color:var(--accent)}
input[type=range]{width:100%;accent-color:var(--accent)}
.btn-row{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.btn-row button{min-height:30px;padding:0 12px;font-size:12px;background:var(--bg)}
.formula{padding:9px 11px;border-radius:10px;background:var(--bg);border:1px solid var(--line);font:500 12.5px/1.6 var(--mono)}
.warn{padding:9px 11px;border-radius:10px;background:var(--accent-soft)}
.hint{color:var(--muted);font-size:12px}
@media(max-width:699px){.layout{grid-template-columns:1fr}}
</style>
</head>
<body>
<main class="wrap">
  <p class="lead" data-zh="示例实验：拖动滑块改变拉力，观察弹簧伸长和读数怎样同步变化。">示例实验：拖动滑块改变拉力，观察弹簧伸长和读数怎样同步变化。</p>
  <div class="layout">
    <section class="stage-card" aria-label="弹簧伸长实验">
      <div class="stage-head">
        <span class="stage-title">弹簧伸长实验</span>
        <span class="status-pill" id="status">静止</span>
      </div>
      <svg id="stage" data-part="spring" viewBox="0 0 760 430" role="img" aria-label="弹簧受拉力伸长示意图"></svg>
      <div class="readout-row" id="readouts" aria-live="polite"></div>
    </section>
    <aside class="panel">
      <section>
        <h2>这个实验看什么</h2>
        <p>在弹性限度内，弹簧伸长量与拉力成正比：<b>F = k·Δx</b>。</p>
      </section>
      <section>
        <h2>调一调</h2>
        <label class="control">
          <span class="label"><span>拉力 F</span><output id="f-out">2.0 N</output></span>
          <input id="f" type="range" min="0" max="10" step="0.5" value="2" aria-label="拉力">
        </label>
        <label class="control">
          <span class="label"><span>劲度系数 k</span><output id="k-out">50 N/m</output></span>
          <input id="k" type="range" min="20" max="100" step="5" value="50" aria-label="劲度系数">
        </label>
        <div class="btn-row">
          <button type="button" id="reset">重置</button>
          <button type="button" id="preset">拉到 5 N</button>
        </div>
      </section>
      <section>
        <h2>为什么</h2>
        <p id="explain"></p>
        <p class="formula" id="formula"></p>
      </section>
      <section>
        <h2>别想错</h2>
        <p class="warn">超过弹性限度后弹簧会变形，F = k·Δx 不再成立；读数也不能只看拉力大小，还要看弹簧本身是否相同。</p>
      </section>
      <p class="hint">把这段模板换成你的模型/现象说明，并保留滑块与读数即可离线运行。</p>
    </aside>
  </div>
</main>
<script>
(function(){
  "use strict";
  var NS = "http://www.w3.org/2000/svg";
  var state = { f: 2, k: 50 };
  var $ = function(id){ return document.getElementById(id); };
  function el(tag, attrs, text){
    var node = document.createElementNS(NS, tag);
    if (attrs) Object.keys(attrs).forEach(function(key){ node.setAttribute(key, attrs[key]); });
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }
  function draw(){
    var svg = $("stage");
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    var dx = state.f / state.k * 1000;
    var len = 120 + Math.min(210, dx * 0.22);
    svg.appendChild(el("rect", { x: 180, y: 24, width: 400, height: 18, rx: 6, fill: "var(--line-strong)" }));
    var y = 42, step = 12, pts = [];
    for (var i = 0; i <= 24; i++){
      var t = i / 24;
      var yy = y + t * len;
      var x = 380 + (i % 2 === 0 ? -28 : 28) * (i === 0 || i === 24 ? 0 : 1);
      pts.push(x + "," + yy);
    }
    svg.appendChild(el("polyline", { points: pts.join(" "), fill: "none", stroke: "var(--accent)", "stroke-width": 5, "stroke-linejoin": "round" }));
    var hy = y + len + 16;
    svg.appendChild(el("rect", { x: 280, y: hy, width: 200, height: 46, rx: 10, fill: "var(--surface)", stroke: "var(--line-strong)" }));
    svg.appendChild(el("text", { x: 380, y: hy + 29, "text-anchor": "middle", "font-size": 15, "font-weight": 700, fill: "var(--ink)", "font-family": "var(--sans)" }, "F = " + state.f.toFixed(1) + " N"));
    svg.appendChild(el("text", { x: 380, y: 400, "text-anchor": "middle", "font-size": 13, fill: "var(--muted)", "font-family": "var(--sans)" }, "伸长量 Δx = " + (state.f / state.k * 100).toFixed(1) + " cm"));
  }
  function render(){
    $("f-out").textContent = state.f.toFixed(1) + " N";
    $("k-out").textContent = state.k + " N/m";
    $("f").value = String(state.f);
    $("k").value = String(state.k);
    $("status").textContent = state.f > 8 ? "接近弹性限度" : "弹性形变";
    var dx = state.f / state.k * 100;
    $("readouts").innerHTML =
      '<div class="readout"><span class="k">拉力 F</span><strong>' + state.f.toFixed(1) + ' N</strong></div>' +
      '<div class="readout"><span class="k">弹簧伸长 Δx</span><strong>' + dx.toFixed(1) + ' cm</strong></div>' +
      '<div class="readout"><span class="k">劲度系数 k</span><strong>' + state.k + ' N/m</strong></div>';
    $("explain").textContent = "拉力从 " + state.f.toFixed(1) + " N 变化时，伸长量与拉力成同一比例；同样拉力下，k 越大弹簧越硬、伸长越小。";
    $("formula").textContent = "Δx = F / k = " + state.f.toFixed(1) + " / " + state.k + " m = " + (dx).toFixed(1) + " cm";
    draw();
  }
  $("f").addEventListener("input", function(e){ state.f = Number(e.target.value); render(); });
  $("k").addEventListener("input", function(e){ state.k = Number(e.target.value); render(); });
  $("reset").addEventListener("click", function(){ state.f = 2; state.k = 50; render(); });
  $("preset").addEventListener("click", function(){ state.f = 5; render(); });
  render();
})();
</script>
</body>
</html>
`;
