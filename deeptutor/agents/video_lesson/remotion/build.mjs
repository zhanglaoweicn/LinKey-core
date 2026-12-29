// Compile a model-written Remotion lesson (Lesson.tsx + the shipped kit) into a browser player
// script. Before bundling, sample frames are rendered in a WebAssembly JavaScript sandbox so
// runtime errors come back to the model instead of reaching the learner.
//
//   node build.mjs <Lesson.tsx> <out.js>
//
// DEEPTUTOR_REMOTION_RUNTIME names the directory whose node_modules holds remotion, react and
// esbuild (see package.json next to this file). Prints one JSON line: {ok, stage, errors, frames}.

import {createRequire} from "node:module";
import {mkdtempSync, writeFileSync, readFileSync, rmSync, realpathSync, existsSync} from "node:fs";
import {tmpdir} from "node:os";
import {dirname, join, resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {evaluateJavaScript} from "../../../services/sandbox/javascript.mjs";

const runtime = resolve(process.env.DEEPTUTOR_REMOTION_RUNTIME || ".");
const require = createRequire(join(runtime, "package.json"));
const esbuild = require("esbuild");
const [lessonArg, outArg] = process.argv.slice(2);
const lesson = realpathSync(resolve(lessonArg)).replace(/\\/g, "/");
const nodePaths = [join(runtime, "node_modules")];

const report = (o) => { console.log(JSON.stringify(o)); process.exit(o.ok ? 0 : 1); };
const fmtErrors = (e) => (e.errors || [e]).slice(0, 12).map((x) =>
  x.location ? `${x.location.line}:${x.location.column} ${x.text}\n    ${x.location.lineText}` : String(x.text || x.message || x));

// The lesson may import only React, Remotion and its own kit; everything else is a compile error.
const ALLOWED = /^(react|react\/jsx-runtime|react-dom|react-dom\/server|react-dom\/client|remotion|@remotion\/player)$/;
const onlyAllowedImports = {
  name: "only-allowed-imports",
  setup(build) {
    const home = dirname(lesson);
    const inside = (p) => p.replace(/\\/g, "/").startsWith(home + "/");
    build.onResolve({filter: /.*/}, (args) => {
      if (args.kind === "entry-point" || ALLOWED.test(args.path)) return undefined;
      // packages pulling in their own dependencies are not the lesson's imports
      if (!args.importer || !inside(args.importer)) return undefined;
      const target = resolve(args.resolveDir, args.path).replace(/\\/g, "/");
      if (target === lesson) return undefined;
      // Never let the trusted compiler inline arbitrary local files or symlink
      // targets into the bundle before the interpreter even sees the code.
      const kit = {"./kit": "kit.tsx", "./kit.tsx": "kit.tsx", "./voice": "voice.ts",
        "./voice.ts": "voice.ts", "./china_outline.json": "china_outline.json",
        "./figures": "figures.tsx", "./figures.tsx": "figures.tsx",
        "./scene_spec": "scene_spec.tsx", "./scene_spec.tsx": "scene_spec.tsx",
        "./lesson-spec.json": "lesson-spec.json"}[args.path];
      if (kit) {
        const path = join(home, kit);
        if (realpathSync(path).replace(/\\/g, "/") === path.replace(/\\/g, "/")) return {path};
      }
      return {errors: [{text: `import "${args.path}" is not allowed; use react, remotion and ./kit only`}]};
    });
  },
};

// Only the interface names used by saved lessons are retained.
const lessonPlayer = join(dirname(fileURLToPath(import.meta.url)), "linkey-player.tsx");
const common = {alias: {"remotion":lessonPlayer, "@remotion/player":lessonPlayer}, bundle: true, jsx: "automatic", nodePaths, logLevel: "silent", plugins: [onlyAllowedImports],
  loader: {".tsx": "tsx", ".ts": "ts"}, define: {"process.env.NODE_ENV": '"production"'}};

// 1. Isolated check: render sample frames through @remotion/player's <Thumbnail>.
const tmp = mkdtempSync(join(tmpdir(), "dt-lesson-"));
const checkEntry = join(tmp, "check.tsx");
const lessonDir = dirname(lesson);
const specPath = join(lessonDir, "lesson-spec.json");
const voicePath = join(lessonDir, "voice.ts");
const specImport = existsSync(specPath)
  ? `import spec from ${JSON.stringify(specPath)};`
  : "const spec = {scenes: []};";
const voiceImport = existsSync(voicePath)
  ? `import {VOICE} from ${JSON.stringify(voicePath)};`
  : "const VOICE = {};";
writeFileSync(checkEntry, `
import ${JSON.stringify(fileURLToPath(new URL("./render-platform.ts", import.meta.url)))};
import {renderToReadableStream} from "react-dom/server.edge";
import {Thumbnail} from "@remotion/player";
import {Lesson, LESSON} from ${JSON.stringify(lesson)};
${specImport}
${voiceImport}
// Streamed rendering reports errors thrown below a Suspense boundary through onError;
// renderToString would silently render the fallback instead.
const render = async (element) => {
  const thrown = [];
  const stream = await renderToReadableStream(element, {onError(error) { thrown.push(error); }});
  await stream.allReady;
  let chars = 0;
  let svg = 0;
  const reader = stream.getReader();
  while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    chars += value.length;
    for (let i = 0; i + 3 < value.length; i++) {
      if (value[i] === 60 && value[i + 1] === 115 && value[i + 2] === 118 && value[i + 3] === 103) svg++;
    }
  }
  return {chars, thrown, svg};
};
export default async function check() {
const errors = [], frames = [], sceneReports = [];
const cfg = LESSON || {};
for (const k of ["durationInFrames", "fps", "width", "height"])
  if (!Number.isFinite(cfg[k]) || cfg[k] <= 0) errors.push("LESSON." + k + " must be a positive number");
if (!errors.length) {
  const n = cfg.durationInFrames, samples = 24;
  for (let i = 0; i <= samples; i++) {
    const f = Math.min(n - 1, Math.round((n - 1) * i / samples));
    const realError = console.error;
    const logged = [];
    console.error = (...a) => logged.push(a.map(String).join(" ").slice(0, 300));
    const {chars, thrown} = await render(<Thumbnail component={Lesson} compositionWidth={cfg.width}
      compositionHeight={cfg.height} durationInFrames={n} fps={cfg.fps} frameToDisplay={f} />);
    console.error = realError;
    frames.push({frame: f, chars});
    for (const e of thrown) errors.push("frame " + f + ": " + ((e && e.message) || e));
    if (!thrown.length && chars < 400) errors.push("frame " + f + ": almost nothing rendered");
    for (const l of logged) if (!/Warning: Each child|useLayoutEffect|The above error occurred/.test(l)) errors.push("frame " + f + " console.error: " + l);
  }
  // Per-scene preview: sample each scene's content window, not just the whole
  // composition. A middle scene can render nothing while the global samples
  // still look fine; this catches blank scenes and scene-local errors.
  const list = Array.isArray(spec.scenes) ? spec.scenes : [];
  let cursor = 0;
  for (let i = 0; i < list.length; i++) {
    const scene = list[i] || {};
    const planned = Math.max(1, Number(scene.frames) || 180);
    const clip = VOICE && VOICE[scene.voice] ? VOICE[scene.voice] : null;
    const audio = clip ? Math.max(0, Number(clip.frames) || 0) : 0;
    const duration = Math.max(planned, 10 + audio + 20);
    const start = cursor;
    cursor += duration;
    const candidates = [start + Math.min(15, duration - 1), start + Math.floor(duration * 0.6)];
    const sampleFrames = [...new Set(candidates.map((f) => Math.max(0, Math.min(n - 1, Math.round(f)))))];
    const samples = [];
    for (const f of sampleFrames) {
      const realError = console.error;
      const logged = [];
      console.error = (...a) => logged.push(a.map(String).join(" ").slice(0, 300));
      const {chars, thrown, svg} = await render(<Thumbnail component={Lesson} compositionWidth={cfg.width}
        compositionHeight={cfg.height} durationInFrames={n} fps={cfg.fps} frameToDisplay={f} />);
      console.error = realError;
      samples.push({frame: f, chars, svg});
      for (const e of thrown) errors.push("scene " + (i + 1) + " frame " + f + ": " + ((e && e.message) || e));
      if (!thrown.length && chars < 400 && svg === 0) errors.push("scene " + (i + 1) + " frame " + f + ": almost nothing rendered");
      for (const l of logged) if (!/Warning: Each child|useLayoutEffect|The above error occurred/.test(l)) errors.push("scene " + (i + 1) + " frame " + f + " console.error: " + l);
    }
    sceneReports.push({index: i, voice: String(scene.voice || ""), heading: String(scene.heading || ""), start, duration, samples});
  }
}
return JSON.stringify({errors: [...new Set(errors)].slice(0, 20), frames, scenes: sceneReports});
}
`);
try {
  await esbuild.build({...common, entryPoints: [checkEntry], outfile: join(tmp, "check.js"), platform: "browser",
    format: "iife", globalName: "__lessonCheck", define: {...common.define, global: "globalThis"}});
} catch (e) {
  rmSync(tmp, {recursive: true, force: true});
  report({ok: false, stage: "compile", errors: fmtErrors(e), scenes: []});
}
// Only source text enters the interpreter. No host functions, objects, imports,
// environment, filesystem or network capabilities are exposed to generated code.
let checked, renderError;
try {
  const {getQuickJS} = require("quickjs-emscripten");
  const source = readFileSync(join(tmp, "check.js"), "utf8") + "\n__lessonCheck.default()";
  const value = await evaluateJavaScript(await getQuickJS(), source, {
    timeoutMs: Number(process.env.DEEPTUTOR_RENDER_TIMEOUT_MS) || 180000,
  });
  checked = JSON.parse(value);
} catch (e) {
  renderError = String(e.message || e).slice(-1500);
} finally {
  rmSync(tmp, {recursive: true, force: true});
}
if (renderError) report({ok: false, stage: "render", errors: [renderError], scenes: []});
if (checked.errors.length) report({ok: false, stage: "render", errors: checked.errors, frames: checked.frames, scenes: checked.scenes || []});

// 2. Browser bundle: the composition inside a <Player> with controls; ?frame=N opens paused there.
const entry = join(dirname(resolve(outArg)), "_entry.tsx");
writeFileSync(entry, `
import {useEffect, useRef} from "react";
import {createRoot} from "react-dom/client";
import {Player} from "@remotion/player";
import {Lesson, LESSON} from ${JSON.stringify(lesson)};
const query = new URLSearchParams(location.search);
const still = query.has("frame") ? Math.max(0, Math.min(LESSON.durationInFrames - 1, Number(query.get("frame")) || 0)) : null;
const LkPlayer = ({initialFrame}) => {
  const ref = useRef(null);
  useEffect(() => {
    window.__lkPlayerRef = ref.current;
    window.__videoLessonGetFrame = () => ref.current?.getCurrentFrame();
  }, []);
  return <Player ref={ref} component={Lesson} durationInFrames={LESSON.durationInFrames} fps={LESSON.fps}
    compositionWidth={LESSON.width} compositionHeight={LESSON.height} initialFrame={initialFrame}
    controls={!window.__lkExport} autoPlay={false} loop={false} moveToBeginningWhenEnded={false} clickToPlay showVolumeControls allowFullscreen
    style={{width: "100%", aspectRatio: LESSON.width + " / " + LESSON.height}} />;
};
createRoot(document.getElementById("player")).render(<LkPlayer initialFrame={still ?? 0} />);
`);
try {
  await esbuild.build({...common, entryPoints: [entry], outfile: resolve(outArg), platform: "browser",
    format: "iife", minify: true});
} catch (e) {
  report({ok: false, stage: "bundle", errors: fmtErrors(e), scenes: checked.scenes || []});
} finally {
  rmSync(entry, {force: true});
}
report({ok: true, stage: "done", errors: [], frames: checked.frames, scenes: checked.scenes || []});
