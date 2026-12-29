// Phase 4b 播放器外置打包：把"每课重复的引擎"从自包含 lesson.html 里拆出来。
//
// 自包含管线（build.mjs）把 react + remotion + @remotion/player + kit + 场景代码
// 一起压进每课的 player.js（~0.8MB 引擎 × 每课重复）。外置打包改为两份产物：
//   engine.js  —— 共享引擎，整个内置课库只打一次：react/react-dom/remotion/
//                @remotion/player/kit/china_outline + LK_MOUNT 挂载器。
//                kit 里的旁白表换成 Proxy shim，渲染时读 window.LK_VOICE。
//   scene.js   —— 每课一份：编译后的 Lesson.tsx + voice 旁白（含音频 base64），
//                引擎以 window.LK_ENGINE 的形式被虚拟 shim 引用。
//                末尾注册：window.LK_VOICE = VOICE; LK_MOUNT({Lesson, LESSON})。
//
// 用法：
//   node externalize.mjs engine --runtime <node_modules 根> --kit <资产目录> --out <engine.js>
//   node externalize.mjs scene  --runtime <node_modules 根> --lesson <Lesson.tsx>
//        [--voice <voice.ts>] --out <scene.js>
//
// 输出一行 JSON：{ok, stage, errors, bytes}。场景编译失败时调用方回退自包含 lesson.html。

import {createRequire} from "node:module";
import {mkdtempSync, writeFileSync, readFileSync, readdirSync, rmSync, existsSync, realpathSync} from "node:fs";
import {tmpdir} from "node:os";
import {dirname, join, resolve} from "node:path";
import {fileURLToPath} from "node:url";

const report = (o) => { console.log(JSON.stringify(o)); process.exit(o.ok ? 0 : 1); };
const fmtErrors = (e) => (e.errors || [e]).slice(0, 12).map((x) =>
  x.location ? `${x.location.line}:${x.location.column} ${x.text}\n    ${x.location.lineText}` : String(x.text || x.message || x));

// ---------------------------------------------------------------- argv
const argv = process.argv.slice(2);
const mode = argv[0];
const opt = (name) => {
  const i = argv.indexOf("--" + name);
  return i >= 0 ? argv[i + 1] : undefined;
};
if (mode !== "engine" && mode !== "scene") {
  report({ok: false, stage: "argv", errors: ["usage: externalize.mjs engine|scene --runtime DIR --kit DIR --out FILE [--lesson F] [--voice F]"]});
}
const runtime = resolve(opt("runtime") || process.env.DEEPTUTOR_REMOTION_RUNTIME || ".");
const kitDir = dirname(fileURLToPath(import.meta.url));
const outPath = opt("out") ? resolve(opt("out")) : undefined;
if (!outPath) report({ok: false, stage: "argv", errors: ["--out is required"]});
const require = createRequire(join(runtime, "package.json"));
const esbuild = require("esbuild");
const nodePaths = [join(runtime, "node_modules")];

const kitPath = join(kitDir, "kit.tsx");
const chinaPath = join(kitDir, "china_outline.json");
const defaultVoicePath = join(kitDir, "voice.ts");

// Only the interface names used by saved lessons are retained.
const lessonPlayer = join(dirname(fileURLToPath(import.meta.url)), "linkey-player.tsx");
const common = {alias: {"remotion":lessonPlayer, "@remotion/player":lessonPlayer}, bundle: true, jsx: "automatic", nodePaths, logLevel: "silent",
  loader: {".tsx": "tsx", ".ts": "ts"}, define: {"process.env.NODE_ENV": '"production"'}};

// ---------------------------------------------------------------- engine mode
if (mode === "engine") {
  const tmp = mkdtempSync(join(tmpdir(), "lk-engine-"));
  const entry = join(tmp, "engine_entry.tsx");
  writeFileSync(entry, `
import {createRoot} from "react-dom/client";
import {Player} from "@remotion/player";
import * as ReactNS from "react";
import * as JsxNS from "react/jsx-runtime";
import * as RdcNS from "react-dom/client";
import * as RdsNS from "react-dom/server";
import * as RdNS from "react-dom";
import * as RemotionNS from "remotion";
import * as KitNS from ${JSON.stringify(kitPath.replace(/\\/g, "/"))};
import outline from ${JSON.stringify(chinaPath.replace(/\\/g, "/"))};

window.LK_ENGINE = {
  react: ReactNS,
  jsxRuntime: JsxNS,
  reactDomClient: RdcNS,
  reactDomServer: RdsNS,
  reactDom: RdNS,
  player: {Player: Player},
  remotion: RemotionNS,
  kit: KitNS,
  chinaOutline: outline,
};

window.LK_MOUNT = function (scene) {
  const cfg = (scene && scene.LESSON) || {};
  const query = new URLSearchParams(location.search);
  const still = query.has("frame")
    ? Math.max(0, Math.min((cfg.durationInFrames || 1) - 1, Number(query.get("frame")) || 0))
    : null;
  createRoot(document.getElementById("player")).render(
    <Player ref={p => {window.__lkPlayerRef=p}} component={scene.Lesson} durationInFrames={cfg.durationInFrames} fps={cfg.fps}
      compositionWidth={cfg.width} compositionHeight={cfg.height} initialFrame={still ?? 0}
      controls autoPlay={false} loop={false} moveToBeginningWhenEnded={false} clickToPlay showVolumeControls allowFullscreen
      style={{width: "100%", aspectRatio: (cfg.width || 16) + " / " + (cfg.height || 9)}} />);
};
`);
  // kit 内部 import "./voice"：引擎侧换成运行时 Proxy，渲染期读 window.LK_VOICE（scene.js 注册）。
  const voiceProxy = {
    name: "engine-voice-proxy",
    setup(build) {
      build.onResolve({filter: /^\.\/voice$/}, (args) => {
        const imp = (args.importer || "").replace(/\\/g, "/");
        if (imp.endsWith("/kit.tsx")) return {path: "lk:voice-proxy", namespace: "lk"};
        return undefined;
      });
      build.onLoad({filter: /.*/, namespace: "lk"}, () => ({contents: `
export const VOICE = new Proxy({}, {
  get(_t, k) { const v = (typeof window !== "undefined" && window.LK_VOICE) || {}; return v[k]; },
  has(_t, k) { const v = (typeof window !== "undefined" && window.LK_VOICE) || {}; return k in v; },
});
`, loader: "js"}));
    },
  };
  try {
    await esbuild.build({...common, entryPoints: [entry], outfile: outPath, platform: "browser",
      format: "iife", minify: true, plugins: [voiceProxy]});
  } catch (e) {
    rmSync(tmp, {recursive: true, force: true});
    report({ok: false, stage: "engine", errors: fmtErrors(e)});
  }
  rmSync(tmp, {recursive: true, force: true});
  report({ok: true, stage: "done", errors: [], bytes: require("node:fs").statSync(outPath).size});
}

// ---------------------------------------------------------------- scene mode
const lessonPath = resolve(opt("lesson") || "");
if (!lessonPath || !existsSync(lessonPath)) report({ok: false, stage: "argv", errors: ["--lesson missing"]});
const voicePath = opt("voice") ? resolve(opt("voice")) : defaultVoicePath;
const src = readFileSync(lessonPath, "utf8");

// 解析 Lesson.tsx 顶部 import 子句（模型产出约定式代码）：默认导入 / 命名导入 / 命名空间导入。
function parseImports(source) {
  const out = [];
  const re = /import\s+(?:type\s+)?([\s\S]*?)\s+from\s*["']([^"']+)["']|import\s*["']([^"']+)["']/g;
  let m;
  while ((m = re.exec(source))) {
    const mod = m[2] || m[3];
    const clause = (m[1] || "").trim();
    const rec = {module: mod, default: null, namespace: null, named: []};
    if (clause) {
      let rest = clause;
      const ns = rest.match(/\*\s+as\s+([A-Za-z_$][\w$]*)/);
      if (ns) { rec.namespace = ns[1]; rest = rest.replace(ns[0], ""); }
      const named = rest.match(/\{([\s\S]*?)\}/);
      if (named) {
        for (let item of named[1].split(",")) {
          item = item.trim();
          if (!item || item.startsWith("type ")) continue;
          const as = item.match(/^([\w$]+)(\s+as\s+([\w$]+))?$/);
          if (as) rec.named.push([as[1], as[3] || as[1]]);
        }
        rest = rest.replace(named[0], "");
      }
      const def = rest.replace(/,/g, "").trim();
      if (def && /^[A-Za-z_$][\w$]*$/.test(def)) rec.default = def;
    }
    out.push(rec);
  }
  return out;
}

const lessonDir = dirname(realpathSync(lessonPath));
const lessonFiles = readdirSync(lessonDir).filter((f) => /\.(ts|tsx)$/.test(f));
const imports = lessonFiles.flatMap((f) =>
  parseImports(readFileSync(join(lessonDir, f), "utf8"))
);
const EXTERNAL = /^(react|react\/jsx-runtime|react-dom|react-dom\/client|react-dom\/server|remotion|@remotion\/player|\.\.?\/(kit|voice|china_outline\.json))$/;

function shimFor(rec) {
  const mod = rec.module;
  const E = "window.LK_ENGINE";
  const namedLines = (container, names) => names
    .map(([from, to]) => `export const ${to} = ${container}.${from};`).join("\n");
  if (mod === "react/jsx-runtime") {
    return `const J = ${E}.jsxRuntime;
export const Fragment = J.Fragment, jsx = J.jsx, jsxs = J.jsxs, jsxDEV = J.jsxDEV || J.jsx;
export default J;`;
  }
  if (mod === "react") {
    return `const E = ${E}.react;
export default E.default !== undefined ? E.default : E;
${namedLines("E", rec.named)}`;
  }
  if (mod === "react-dom/client") {
    return `const E = ${E}.reactDomClient;
export const createRoot = E.createRoot, hydrateRoot = E.hydrateRoot;
export default E;`;
  }
  if (mod === "react-dom/server") {
    return `const E = ${E}.reactDomServer;
${namedLines("E", rec.named)}
export default E;`;
  }
  if (mod === "react-dom") {
    return `const E = ${E}.reactDom;
${namedLines("E", rec.named)}
export default E;`;
  }
  if (mod === "remotion") {
    return `const E = ${E}.remotion;
${namedLines("E", rec.named)}
export default E.default !== undefined ? E.default : E;`;
  }
  if (mod === "@remotion/player") {
    return `const E = ${E}.player;
${namedLines("E", rec.named)}
export default E;`;
  }
  if (mod === "./kit" || mod === "./kit.tsx") {
    return `const E = ${E}.kit;
${namedLines("E", rec.named)}
export default E.default !== undefined ? E.default : E;`;
  }
  if (mod === "./china_outline.json") {
    const outline = JSON.parse(readFileSync(chinaPath, "utf8"));
    const keys = Object.keys(outline).filter((k) => /^[\w$]+$/.test(k));
    return `const O = ${E}.chinaOutline;
export default O;
${keys.map((k) => `export const ${k} = O.${k};`).join("\n")}`;
  }
  if (mod === "./voice" || mod === "./voice.ts") {
    // 场景侧：把真实 voice.ts（含旁白音频 base64）打进来，并在加载时挂到 window.LK_VOICE
    // —— 引擎里的 kit Proxy 在渲染期读它。realpath 防符号链接逃逸（与 build.mjs 同纪律）。
    const real = realpathSync(voicePath).replace(/\\/g, "/");
    return `import {VOICE} from ${JSON.stringify(real)};
if (typeof window !== "undefined") window.LK_VOICE = VOICE;
export {VOICE};
export default VOICE;`;
  }
  return null;
}

const sceneShims = {
  name: "scene-engine-shims",
  setup(build) {
    build.onResolve({filter: /.*/}, (args) => {
      if (args.kind === "entry-point") return undefined;
      const mod = args.path;
      // JSX runtime 无论从哪个源文件引入，都必须走引擎侧，否则会出现两份 React。
      if (mod === "react/jsx-runtime" || mod === "react/jsx-dev-runtime") {
        return {path: "lk:shim:" + mod, namespace: "lk"};
      }
      if (!EXTERNAL.test(mod)) return undefined;
      // Lesson 目录内的任何源文件（Lesson.tsx / scene_spec / figures …）都按 shim 处理；
      // 只认 Lesson.tsx 会把 scene_spec 里的 react/remotion 打进场景，渲染时 hooks 报 null。
      let imp = "";
      try { imp = realpathSync(args.importer); } catch { imp = args.importer || ""; }
      imp = imp.replace(/\\/g, "/");
      if (!imp.startsWith(lessonDir.replace(/\\/g, "/") + "/")) return undefined;
      if (!shimFor({module: mod, default: null, namespace: null, named: []})) return undefined;
      return {path: "lk:shim:" + mod, namespace: "lk"};
    });
    build.onLoad({filter: /.*/, namespace: "lk"}, (args) => {
      const mod = args.path.slice("lk:shim:".length);
      if (mod === "react/jsx-runtime" || mod === "react/jsx-dev-runtime") {
        return {contents: shimFor({module: "react/jsx-runtime", named: []}), loader: "js"};
      }
      // 同一模块可能被 import 多次（典型：先 import type {Scene}，再 import {Title,...}）。
      // 合并所有命名的值导出；只取第一条会拿到 type-only 的空导出，导致
      // “No matching export” 而白白回退自包含 HTML。
      const recs = imports.filter((r) => r.module === mod);
      const named = [];
      for (const r of recs) {
        for (const item of r.named || []) {
          if (!named.some((x) => x[0] === item[0] && x[1] === item[1])) named.push(item);
        }
      }
      const rec = {module: mod, named};
      const contents = shimFor(rec);
      if (contents == null) return {errors: [{text: `cannot shim "${mod}" for external player build`}]};
      return {contents, loader: "js"};
    });
  },
};

const tmp = mkdtempSync(join(tmpdir(), "lk-scene-"));
const entry = join(tmp, "scene_entry.ts");
// 旁白注册必须是入口的**第一个 import**：ESM 语义下入口自身的语句在全部 import
// 求值完才执行，而 Lesson.tsx 模块体（lessonLength → clip → VOICE[id]）在 import
// 阶段就要读旁白表。独立模块在自己的模块体里注册，保证先于 Lesson.tsx 执行。
const register = join(tmp, "voice_register.ts");
writeFileSync(register, `import {VOICE} from ${JSON.stringify(realpathSync(voicePath).replace(/\\/g, "/"))};
if (typeof window !== "undefined") (window as any).LK_VOICE = VOICE;
export {VOICE};`);
writeFileSync(entry, `import ${JSON.stringify(register.replace(/\\/g, "/"))};
export {Lesson, LESSON} from ${JSON.stringify(lessonPath.replace(/\\/g, "/"))};`);
try {
  await esbuild.build({...common, entryPoints: [entry], outfile: outPath, platform: "browser",
    format: "iife", globalName: "LK_SCENE", minify: true, plugins: [sceneShims],
    footer: {js: ';window.LK_VOICE&&window.LK_MOUNT&&window.LK_MOUNT(LK_SCENE);'}});
} catch (e) {
  rmSync(tmp, {recursive: true, force: true});
  report({ok: false, stage: "scene", errors: fmtErrors(e)});
}
rmSync(tmp, {recursive: true, force: true});
report({ok: true, stage: "done", errors: [], bytes: require("node:fs").statSync(outPath).size});
