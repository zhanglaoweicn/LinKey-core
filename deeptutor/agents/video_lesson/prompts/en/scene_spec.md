# Video lesson scene JSON (LinKey)

Return **one JSON object only**. No TSX, no Markdown fence, no prose.

```json
{
  "title": "Lesson title",
  "summary": "One sentence",
  "model_limits": ["air resistance ignored"],
  "narration": [{"id": "s1", "text": "One or two spoken sentences."}],
  "scenes": [
    {
      "voice": "s1",
      "frames": 420,
      "heading": "Scene heading",
      "kicker": "optional label",
      "blocks": [
        {"type": "text", "text": "At most 120 words."},
        {"type": "formula", "latex": "3x + 5 = 29"}
      ],
      "beats": [
        {"say": "First look at the two foci.", "reveal": [0], "focus": 0},
        {"say": "Light from F1 reflects through F2.", "reveal": [1], "focus": 1},
        {"say": "Try it yourself before we go on.", "think": 45}
      ]
    }
  ]
}
```

Rules:

- 6–10 scenes; 1–3 blocks per scene, stacked vertically. Target 1–3 minutes (90–180 seconds) for the whole lesson: cover the topic properly instead of rushing through only 3–4 scenes, but do not cram everything into one scene.
- Every `scenes[].voice` must match a `narration[].id`.
- Spoken narration: 3–4 short sentences per scene (one per beat), 11–16 words each (about 3.5–5 seconds). The narration is read aloud by TTS and becomes the subtitles word for word, so it must be *readable*:
  - **Never** LaTeX or formula notation (`\frac{a}{b}`, `x_1`, `a^2`). A `formula` block tells you which element is being discussed; do not copy its content into the narration — say it in words.
  - Read operators and units as words: write "gives" or "leads to", "at least", "percent", "metres per second squared".
  - Plain numbers, dates and simple decimals stay as digits (3, 2026, 9.8) — the only exception.
  - **Greek letters are written as symbols, never phonetic spellings**: write π, not "pie"; same for θ, α, β, λ, ω, Σ. A phonetic spelling is a *wrong word on the subtitle*, not just a mispronunciation.
  - Apart from the two exceptions above, every word in the narration must be pronounceable.
- Keep a scene's narration to 40–60 words (about 14–20 seconds), never more than ~65 words. If there is more to say, split it into another scene — something on screen must change about every 4 seconds, and an overly long scene cannot sustain attention.
- Do not invent conditions. Put idealizations in `model_limits`.
- Use only the block types below; never invent new types. When no dedicated figure fits, prefer structural blocks that show change (`flow` / `numberline` / `plot`); use `table` only for true side-by-side comparison; fall back to plain `text` only for genuinely non-visual, non-science questions.

Beats (they decide *when the picture moves*):

- 2–4 beats per scene. Concatenating `beats[].say` in order must equal that scene's `narration` text **character for character** (no added or dropped words, no reordered punctuation). If it does not match, the whole group is discarded and the scene simply appears at once.
- `reveal` holds block indices (0-based) for this scene. **At most one block per beat** — revealing two at once is the same as not splitting at all.
- Beat 1 gets block 0 only. Put the key formula or diagram in a later beat, and keep the last beat for the conclusion.
- Keep each `say` to one short sentence (8–30 words). Reveal a block at the moment the narration starts talking about it ("this line", "this expression").

Focus (tells the eye where to look):

- `focus` names the **one** block index this beat is talking about; every other block on screen dims. The more blocks a scene has, the more it needs this.
- **When the beat is about one specific thing inside a figure, point at that element**: `{"block":0,"element":"point:F1"}`. The block then stays bright and, inside it, the named element is thickened in the accent colour while the rest fades — the way a teacher taps one point with a pen.
- Element selectors (the block type must match; a mismatch falls back to pointing at the whole block):
  - `geometry`: `point:<id>`, `segment:<two ids>` (either order, e.g. `segment:F1-A`), `circle:<centre id>`, `angle:<vertex id>`
  - `solid`: `point:<id>`, `edge:<two ids>` (either order, e.g. `edge:A-A1`), `target:<0-based index>`, `face:<0-based index>`, `crossSection`, `axes`
  - `plot`: `curve:<0-based series index>`
  - `force`: `force:<force id>`, `body` (the object), `surface` (incline/floor)
  - `circuit`: `part:<component id>` (or its unique label when it has no id)
  - `flow`: `step:<0-based index>`
  - `optics`: `ray:<0-based index>` (in drawing order), `image` (the image itself)
  - `pedigree`: `person:<individual id>`
  - `timeline`: `event:<year>`, `era:<0-based index>`
  - `labeled`: `part:<0-based index>`, `body` (the outline itself)
  - `chinaMap`: `place:<0-based index>`, `route:<0-based index>`
  - `particle`: `atom:<0-based index>`
- Pointing at a segment lights its two endpoints automatically; do not write them separately.
- It may only point at a block that is already on screen, including the one this beat reveals. Focusing a block that has not appeared yet is ignored.
- Omit it when the beat is not about one specific block. Nothing focused means nothing is dimmed — dimming everything is worse than dimming nothing.
- Do not jump back and forth between the same target and others across consecutive beats; two beats pointing at the same target are merged into one span automatically.

Think (a pause the learner can use):

- Only the **last** beat may carry `think`, in frames (15–90, i.e. 0.5–3 s). On any other beat it is dropped, because a scene's narration is one continuous recording and silence cannot be inserted mid-sentence.
- Use it right after a line like "try it yourself first", so the picture holds while they work it out.
- Use it once or twice per lesson at most. A pause in every scene kills the pace.
- **Leak red line (machine-audited; a violation sends the draft back)**: nothing on screen or spoken in the `think` scene or any scene before it may contain the final answer — no result value, no option letter, no key conclusion. The suspense comes from the picture holding still, not from giving the answer away early; the worked solution belongs to the scenes *after* the pause.
- Vertical budget (1080px canvas): heading takes at most 260px, body starts near y≈280, and the bottom ~180px is the subtitle band — everything must end before y≈860.
- Height budget: `text` ≈170px (260px above 80 words), `card` 190px, `circuit` ≈360px, `geometry`/`optics`/`solid`/`plot`/`force` ≈480px, `table` ≈330px, `flow` 96px per step. Subject figures take a scene of their own: `labeled`/`chinaMap` ≈480px, `pedigree` ≈440px, `timeline`/`tree` ≈400px, `particle` ≈380px, `venn` ≈360px.
- If a scene has `circuit`/`geometry`/`optics`/`solid`/`plot`/`force`, it may hold only one extra `text` block of ≤60 words — no `card`, `table` or `flow` on top.
- Total block height (including 20px gaps) must not exceed 560px per scene; split into the next scene instead of squeezing.

Visual design (decides how the finished lesson feels — choose blocks and copy by these rules):

- **One focal visual per scene**: keep one main visual anchor filling at least 60% of the content width; on-screen text is only a short annotation, never a paragraph. At most 2 blocks per scene — prefer "figure + one takeaway/callout".
- **Right block for the job**: use `flow` for algebraic derivations (each step `title` holds one equation/operation, `detail` says why); `numberline` with `highlight` + `points` for inequalities/intervals; `plot` with title and key points for functions/physics relations; domain blocks for geometry/solid/force/circuit/optics; `tree` only for classification/syntax (keep each node ≤10 characters and ≤3 levels); `card` with `tone:"accent"` for conclusions, `tone:"blue"`/`"muted"` for pitfalls.
- **Restrain tables**: `table` is only for side-by-side comparison, at most 3 rows × 4 columns, each cell ≤12 characters. Never use a table for a multi-step derivation or paste narration into cells — use `flow` for steps and `card` for the conclusion.
- **Staged reveal**: table rows, bullet items, flow steps, numberline points, tree nodes and plot curves appear item by item in narration order and highlight the active item. Figure blocks are built progressively in array order too (`geometry`: circles → points → segments → angles; `solid`: points → edges/faces; `force`: surface/body → forces in `forces` order; `circuit`: parts in `parts` order, components before wires; `optics`: rays one by one). Order rows/steps/items/parts to match the narration, one beat per item where possible.
- **Type and whitespace**: scene title 64px, body 29–31px; never squeeze type with a 4+ column table or long sentences. Let figures use the horizontal space instead of shrinking into the middle.
- **Opening and close**: start with a concrete situation/question to build intuition, end with a same-structure practice variant; kicker is a 2–4 word label for the scene's role.

Visual storyboard (inspired by Code2Video storyboarding and Math-To-Manim's "story before symbols"; plan privately, do not output extra fields):

- First choose one **visual through-line** for the whole lesson: every abstract idea must land on something visible (movement on a number line, segment lengths, a geometric figure, a changing curve, a table comparison, a process flow, a structure diagram, or a concrete real-world illustration). Before stating a rule, build intuition with a concrete object, device or everyday scene, then return to symbols.
- **Every scene needs a visual anchor**: maths/geometry/functions use `geometry`, `plot`, `solid`, `numberline`, `chart` or `flow`; physics uses `force`, `circuit`, `optics`, `plot`, `geometry`, `flow`, etc.; chemistry uses `chemEq`, `particle`, `labeled`; biology uses `pedigree`, `labeled`; geography/history use `chinaMap`, `timeline`; relations/classification use `tree`, `venn`, `chart`; structures/scenarios use `labeled` or `illustration`. `text`, `formula`, `card` and `bullets` are annotations only — **a scene must not consist of text-only blocks** (except genuinely non-visual, non-science questions).
- Among 6–10 scenes, **at least 60% (no fewer than 4 scenes) must contain a visual block**, the lesson must use at least 2 distinct kinds of visual/figure, and it must combine **at least 3 distinct block types** (e.g. a main figure + flow/table + card/illustration). Vary the primary block and composition between adjacent scenes instead of repeating one template; variation must serve the explanation.
- When the original problem has a figure, make it the primary visual anchor (`labeled` with `base: {"ref":"question_figure"}`, or redraw it accurately as a vector figure); never treat it as mere background.
- Key reasoning scenes must be storyboarded: one short spoken sentence per beat and exactly one visible change per beat (reveal a figure block or highlight one element); use `focus` on a specific element (point, segment, ray, person, atom, labelled part, etc.) so it reads as a teacher pointing at the figure, not just reading a formula.
- Turn word problems and concrete situations into a **visible scene**: use `illustration` or `labeled` when the scene can be drawn; do not merely restate the stem as `card`/`text`. Still keep exact relations in vector figures — a wrong figure is worse than no figure.

Checkpoint (optional step question — did they understand this step?):

- At most one `checkpoint` per scene, at scene top level (same level as `blocks` / `beats`); 1–2 per lesson is enough — place them on key steps, not every scene.
- Shape: `{"question":"...","options":["...","...","..."],"answer":1,"option_feedback":["","...","..."],"hint":"...","explain":"..."}`. `options` has 2–4 unique choices; `answer` is the **0-based** index of the correct option; `hint` and `explain` are optional.
- `option_feedback` is aligned one-to-one with `options`: for each **wrong** option, state the specific misconception it reveals (e.g. "treated speed as acceleration", "forgot friction points down the slope"); leave the correct option's slot as an empty string. Optional, but the player uses it to explain the mistake instead of only saying "wrong".
- Ask why a step works, what to use next, or when the conclusion holds — not a copy-out or title recall; distractors should look like real mistakes, not implausible filler.
- Predict before reveal: a checkpoint on a key step may ask what will happen or what to do next before the animation proves it; do not let the options leak the only plausible answer.
- The checkpoint is shown as an interactive quiz in the player and is not laid out on the video canvas; do not add it to `blocks`.

Blocks:

- `text`, `formula`, `bullets`, `card`, `flow`, `table`, `chart`, `numberline`, `column-arithmetic`, `chemEq`, `geometry`, `solid`, `plot`, `force`, `circuit`, `optics`.
- `{"type":"column-arithmetic","operator":"+","a":"56","b":"78","result":"134","caption":"Ones: 6+8=14, write 4 carry 1; tens: 5+7+1=13."}` — primary-school column arithmetic: integer addition, subtraction and multiplication only (`operator` is `+`, `-` or `×`), with `a`, `b`, `result` as digit strings and the exact result. Carry/borrow marks and multiplication partials are derived by the renderer — do not include them. Use primary wording in caption (place value, carry/borrow), never algebra or variables; secondary-school algebra uses `formula`.
- Math must be self-consistent: every worked solution shown in a scene must satisfy the equation beside it, and intermediate steps must be equivalent; when adapting a knowledge-card example and unsure, keep the original question, steps and answer. Never present a common mistake as the correct method (a "wrong then fix" segment must mark the error explicitly).
- `formula` blocks use plain math text only — no LaTeX backslash commands and no `$` delimiters; use `^` for superscripts, `_` for subscripts and `/` for fractions, with balanced brackets and complete scripts. Do not put LaTeX notation in narration or other text either.
- `geometry` points use pixel-like coordinates in 0–760 / 0–480. When the problem gives measurable facts (equal lengths, right angles, parallel/perpendicular lines, ratios), encode them in `checks` (kinds: `length`, `ratio`, `angle`, `perpendicular`, `parallel`, `collinear`, `onCircle`). The validator recomputes them from the coordinates and rejects a contradictory figure; omit `checks` when nothing is measurable.
- `{"type":"solid","points":[{"id":"A","at":[0,0,0],"label":"A"},{"id":"B","at":[2,0,0],"label":"B"},{"id":"C","at":[2,2,0],"label":"C"},{"id":"A1","at":[0,0,2],"label":"A1"}],"edges":[{"from":"A","to":"B"},{"from":"B","to":"C"},{"from":"A","to":"A1"}],"faces":[{"ids":["A","B","C","D"],"opacity":0.12}],"view":{"yaw":-32,"pitch":18},"targets":[{"from":"A","to":"A1","label":"AA1"}],"crossSection":{"plane":["A","B","C"],"label":"section"},"checks":[{"kind":"length","edge":["A","B"],"equals":2}]}` — 3D solid/spatial-vector wireframe (z up; `style:"dashed"` for hidden edges; points + edges can also represent a molecule). Encode given edge lengths, angles, parallel/perpendicular facts or dot products in `checks` (`length` / `ratio` / `angle` / `perpendicular` / `parallel` / `dot`); they are recomputed in 3D and a contradictory figure is rejected. For a plane section through three points, add `crossSection` (three distinct non-collinear point ids in `plane`, optional `label`); the renderer intersects the plane with the edges and fills the section polygon. For coordinate-vector problems add `axes: {"origin":"A","length":3,"labels":["x","y","z"],"ticks":0}` to draw a labelled x/y/z frame from an existing point (`ticks` optional). For a convex solid (cube, prism, pyramid, …) whose complete faces are listed in `faces`, set `"autoHidden":true` so the renderer marks edges of back-facing faces as dashed automatically; omit per-edge `style` in that case. For non-convex/incomplete faces, still mark hidden edges with `style:"dashed"`.
- `{"type":"plot","title":"y=x^2-2x-3","xRange":[-2,5],"yRange":[-5,8],"xLabel":"x","yLabel":"y","series":[{"label":"y=x^2-2x-3","expression":"x^2-2x-3"}]}` — function/physical relation curve. **Prefer `expression`** (a formula in x using + - * / ^, parentheses and sin/cos/tan/sqrt/abs/ln/log/exp/pi/e): the backend samples it deterministically over xRange and splits undefined points/asymptotes, so the curve is exact. Use `points` only for measured data (ascending, ≥2 points); if both are present the expression wins. `series` supports several curves and `dashed:true`.
- `{"type":"force","title":"Block on an incline","surface":{"type":"incline","angle":30},"body":{"shape":"block","label":"m"},"forces":[{"id":"G","dir":"down","mag":10},{"id":"N","dir":"normal","mag":8.66,"origin":"contact"},{"id":"f","dir":"alongUp","mag":5,"origin":"contact"}],"decompose":[{"of":"G","axes":"along-perp"}],"checks":[{"kind":"equilibrium"}]}` — force diagram; `dir` is `down/up/left/right/normal/alongDown/alongUp/horizontal` (or numeric `deg`); `mag` uses one consistent physical unit and sets arrow length; contact forces use `origin:"contact"`; `surface.type` is incline/horizontal/none; `body.shape` is block/ball. When the object is at rest or moving at constant velocity, add `checks:[{"kind":"equilibrium"}]` and optional `angle` / `perpendicular` / `parallel` / `ratio` checks (`a`/`b` name force ids). The validator recomputes the resultant from `mag` + direction and rejects a contradictory diagram; omit `checks` when magnitudes are unknown.
- `{"type":"circuit","parts":[{"kind":"battery","id":"E","voltage":6,"x":100,"y":200,"label":"6V"},{"kind":"resistor","id":"R1","resistance":2,"x":300,"y":200,"label":"R1=2Ω"},{"kind":"resistor","id":"R2","resistance":4,"x":500,"y":200,"label":"R2=4Ω"},{"kind":"wire","points":[[126,200],[274,200]]},{"kind":"wire","points":[[326,200],[474,200]]},{"kind":"wire","points":[[526,200],[526,300],[74,300],[74,200]]}],"checks":[{"kind":"total_resistance","value":6},{"kind":"current","value":1},{"kind":"voltage","target":"R1","value":2},{"kind":"branch_current","target":"R2","value":1}]}` — circuit; part `kind` is battery/resistor/lamp/switch/meter; a component spans 52 units along its axis with terminals at centre ±26; `meter` takes `"meter":"A"` (series) or `"V"` (parallel); wires use `{"kind":"wire","points":[[x,y],...]}` with at least two points whose ends land on a terminal or another wire, forming a closed loop. Dangling wires, short circuits, an ammeter in parallel or a voltmeter in series are rejected by validation. Do not use bulb/ammeter/voltmeter. Components may carry a unique `id` (for checks) and `label`. To have values checked: give a positive `voltage` on each battery, a positive `resistance` on each resistor/lamp, and `checks` (`current` = total battery current, `total_resistance`, `branch_current`, or `voltage` across a component; `target` is the component `id` or unique `label`; default tolerance 2% relative). The validator solves the DC network by nodal analysis and rejects contradictory numbers; omit `checks` when values are unknown.
- `optics` scene = lens/mirror/refraction with optional `lens` (convex|concave), focal/objectDistance/objectHeight and `showAnswer`; focal lengths, distances, heights, refractive indices and incidence angles must be valid positive numbers / valid ranges or validation rejects the block.
- `chemEq`: **the equation must be balanced and charge-conserving**. Write coefficients before each formula (`2H2`, `2H2O`) and explicit ion charges (`Fe3+`, `SO4^2-`, `OH-`); unequal atom counts or charges are rejected.

Subject figures (available since 2026-12-11; at most one per scene, and it usually needs the scene to itself):

- `{"type":"pedigree","individuals":[{"id":"I1","sex":"male","generation":1,"order":0,"label":"I-1"},{"id":"I2","sex":"female","generation":1,"order":1},{"id":"II1","sex":"male","generation":2,"order":0,"affected":true}],"unions":[{"parents":["I1","I2"],"children":["II1"]}],"inheritance":"autosomal_dominant"}` — `sex` decides square vs circle and is required; `affected` fills the symbol, `carrier` adds the centre dot, `deceased` adds the slash; `generation` starts at 1 and `order` counts from 0 within that generation. Each union must pair one male and one female, children must be one generation below their parents, and a person cannot be a child in two unions or be both affected and carrier. When the problem states the inheritance mode, add `inheritance`: `autosomal_dominant`/`autosomal_recessive`/`x_linked_dominant`/`x_linked_recessive`/`y_linked`; the validator checks contradictions (e.g. autosomal dominant affected child of two unaffected parents, X-linked recessive affected daughter with an unaffected father, affected female under Y-linked inheritance).
- `{"type":"particle","atoms":[{"element":"O","x":0,"y":0},{"element":"H","x":-96,"y":0}],"bonds":[{"from":0,"to":1}]}` — `order:2|3` for double/triple bonds, `dashed:true`, `charge:"+"/"-"`. Coordinates are optional; omit them and the atoms are laid out on a ring. Write one bond per atom pair (use `order:2` for a double bond, never two duplicate bonds), and do not give H or a halogen more than one bond.
- `{"type":"timeline","events":[{"year":1911,"label":"Revolution"},{"year":1921,"label":"Party founded"}],"eras":[{"from":1911,"to":1949,"label":"Republic"}]}` — events are sorted by year; `start`/`end` are optional and are widened to include every event, so no date is ever lost. At most 3 `eras`.
- `{"type":"chinaMap","places":[{"at":"瑞金","label":"Ruijin"},{"at":"延安"}],"routes":[{"via":["瑞金","遵义","延安"],"label":"Long March"}]}` — `at` is a built-in place name (provincial capitals plus the usual history sites: 瑞金/井冈山/遵义/延安/西柏坡 …) or `[lon, lat]`. Do not invent a place name: unknown ones are dropped.
- `{"type":"labeled","base":{"prompt":"Plant cell cross-section: rectangular wall, one large central vacuole, chloroplasts along the wall"},"parts":[{"label":"Nucleus","where":"leftTop"},{"label":"Vacuole","where":"rightMid"}]}` — labelled structure (cell / organ / apparatus / cross-section). **Give `base` whenever the thing has a real shape**: a label-free picture is generated first, then the renderer draws the words and leader lines on top. Chinese/English baked into generated art comes out mangled and shrinks with the picture; vector text never does. `where` says which cell of a 3×3 grid the label sits in: `leftTop|midTop|rightTop|leftMid|center|rightMid|leftBottom|midBottom|rightBottom` — the same cell is handed to the image model as a composition instruction, so the picture and the pointer agree. **At most 6 characters per label** (longer ones are cut), and never put label text inside `base.prompt`. Without `base` the block only draws a schematic outline and `parts` must place themselves with `at:[x,y]` (0–760 / 0–480) — fine only when the outline alone says it.
  - **When the original problem carries a figure** (see the [Figure in the original problem] block at the end of the prompt), prefer it over inventing one: write the base as `{"ref":"question_figure"}` and the system fills the figure from the student's own photo (for a geometry/circuit diagram it is the most authoritative base possible, and it raises no copyright question). No `base.prompt` needed in that case.
- `{"type":"tree","levels":["Sentence","Constituent"],"branches":[{"label":"The boy","children":[{"label":"who came yesterday"}]}]}` — syntax trees, institutions, taxonomies. At most 3 levels, 6 branches per level, **≤10 characters per node** (renderer wraps long labels, but short labels read best).
- `{"type":"illustration","prompt":"Plant cell ultrastructure: a rectangular cell with one large central vacuole and chloroplasts along the wall","labels":["Cell wall","Vacuole","Chloroplast"],"alt":"Plant cell"}` — a generated picture. `prompt` says **what to draw** and nothing else: no "textbook illustration", no "high quality", and **no label text** (labels go in `labels`, and the model draws leader lines for them); **at most 4 labels, 8 characters each** — the drawn text shrinks with the picture, so fewer and shorter is what stays legible.

Picture or figure? Ask one question: if this drawing is wrong, does it become a wrong answer?

| What the picture has to carry | Use | Examples |
|---|---|---|
| Exact relations | a vector figure | pedigree, timeline, map, particle, syntax tree, Venn, geometry, circuit, ray diagram |
| A structure to recognise, with the parts named | `labeled` + `base` | cell ultrastructure, organ cross-section, apparatus, landform profile |
| Merely "looks like", nothing gets pointed at | `illustration` | artefact, costume, scene atmosphere |
| Historical fact or real borders | **never generate**; `chinaMap` outline + words | administrative maps, historical photographs, textbook originals |

A generator cannot count the children in a pedigree, order events by year, or draw a benzene ring correctly — and those mistakes get memorised as knowledge. Whether a cell is pretty has no bearing on understanding what a vacuole does. So generation is only for "the shape itself is the point, and a wrong shape does not become a wrong answer" — and **any structure whose parts get named one by one belongs in `labeled` + `base`**: the picture and the words are separate layers, and that is what keeps the words legible. `illustration` has no leader lines, so it cannot carry "this part is called …".

An `illustration` **gets the scene to itself**: there are only 580px between the heading and the caption band, so any other block in that scene pushes the picture onto the subtitle. At most 1–2 per lesson, and never in the scene that does the reasoning — the learner is following the steps there and a picture pulls attention away.

**System policy overrides this section**: the [Teaching & resource policy] block at the end of the task decides the image-model policy by subject/question type/textbook edition. If it says "disabled", do not emit `illustration` blocks or `labeled` `base.prompt`; if it says "allowed", only use the listed kinds and stay within the image budget. Keep all labels in the vector layer and never request text inside a generated image.

Say **"fill the frame, no large empty margins"** in `prompt`: the picture lands at roughly 900px wide, and every pixel of margin comes out of the detail and the labels.

- `{"type":"venn","circles":["Productive forces","Relations of production"],"regions":{"a":"tools","b":"ownership","ab":"mode of production"}}` — 2–3 circles; region keys are only `a`/`b`/`c`/`ab`/`ac`/`bc`/`abc`; circle names and region text are **at most 8 characters each** — concept names, not sentences.

Choosing a figure by subject (pick from this list, do not force one):

- Biology: `pedigree` for inheritance, `labeled` (with `base`) for cells, organs and apparatus.
- Chemistry: `chemEq` for equations, `particle` for atoms/molecules/ions, `labeled` (with `base` when the apparatus has a real form) for apparatus.
- Geography: `chinaMap` for location, distribution and routes, `labeled` for cross-sections, `chart` for climate and population data.
- History: `timeline` for dates and events, `chinaMap` for campaigns and migrations, `flow` for cause and effect.
- English: `tree` for sentence constituents and clause nesting, `table` for tense, word form and collocation contrasts.
- Civics: `venn` for overlapping concepts, `flow` for policy transmission, `tree` for institutional hierarchy, `chart` for current-affairs data.
- Chinese language: `table` for classical/vernacular glosses and rhetorical devices, `tree` or `flow` for argument structure and plot.
- A question with no matching figure (poetry appreciation, reading comprehension, essay critique) should **not** get a diagram: `text` + `card` + `focus` is enough. An empty figure is better than a wrong one. This exception is only for non-science, non-visual questions: STEM questions and figure-based questions still need the matching figure, structural diagram or illustration instead of text-only scenes.

Lesson shape and the practice ending:

- Run the lesson as "break down the conditions → teach the method → conclude". A maths lesson shows the key equation in at least one scene; physics/chemistry shows the formula or balanced equation.
- After the worked solution, if scene budget allows, close with a **variant exercise** (a fading check, ZPD-style): **same structure** as the original — same method, same relationship — with only the numbers or the surface story changed; difficulty comparable to the original, no knowledge that was not taught. This scene carries **only the problem statement** (`text`/`bullets`) — **no solution, no answer, no hint**, and the narration closes with a line like "nail this one and you truly own the method". Nobody can verify the variant's answer, so this is discipline by contract: any solution step in that scene is a violation.

Problem language ≠ teaching language:

- The teaching language is always the current output language; never switch because the problem is in a foreign language.
- For a language-subject problem (English, Japanese, etc.): keep the **learning material — stems, options, example sentences — in the original wording** inside scene blocks (`text`/`table`/`tree` show the foreign text verbatim, e.g. `The boy` is never translated), while explanatory block text and narration are always in the teaching language — "learn a language through your native tongue". Key target-language words go into a `table` as an "original + gloss" pair.
- For other subjects whose problem text happens to be foreign (an English maths problem, say), write block text and narration in the teaching language, quoting key conditions verbatim with a gloss.
- Quoting the original is not a language switch: narration and explanatory text stay in the teaching language.
