export interface GeoGebraCommandAPI {
  evalCommand: (command: string) => boolean
  setColor?: (object: string, red: number, green: number, blue: number) => void
  setLineThickness?: (object: string, thickness: number) => void
  setLineStyle?: (object: string, style: number) => void
  setPointSize?: (object: string, size: number) => void
  setFilling?: (object: string, filling: number) => void
  exists?: (object: string) => boolean
}

export type GeoGebraCommandFailure = {
  command: string
  kind: 'construction' | 'style'
}

/**
 * Style commands accepted by both GeoGebra syntaxes (`SetColor[...]` and
 * `SetColor(...)`). The backend validator normalizes parentheses to brackets,
 * so bracket parsing is the path that actually runs in the app.
 */
const STYLE_COMMAND_RE =
  /^\s*(SetColor|SetColour|SetLineThickness|SetLineStyle|SetPointSize|SetFilling)\s*[\[(]([\s\S]*)[\])]\s*$/i

/**
 * Applet/UI scripting commands the embedded GeoGebra build does not support.
 * The visualizer prompt forbids them; if a model emits one anyway, dropping it
 * silently is better than showing an "Unknown command" line that cannot be
 * acted on. It never affects the geometry.
 */
const UNSUPPORTED_COMMAND_RE =
  /^\s*(SetLabelVisible|SetLabelMode|SetVisible|SetConditionToShowObject|SetLayer|ZoomIn|ZoomOut|Pan)\s*[\[(]/i

const NAMED_COLORS: Record<string, [number, number, number]> = {
  black: [0, 0, 0],
  white: [255, 255, 255],
  red: [255, 0, 0],
  green: [0, 128, 0],
  blue: [0, 0, 255],
  yellow: [255, 255, 0],
  orange: [255, 165, 0],
  purple: [128, 0, 128],
  gray: [128, 128, 128],
  grey: [128, 128, 128],
  cyan: [0, 255, 255],
  magenta: [255, 0, 255],
  brown: [165, 42, 42],
  pink: [255, 192, 203],
}

function splitTopLevel(raw: string): string[] {
  const args: string[] = []
  let current = ''
  let depth = 0
  let quoted = false
  for (const char of raw) {
    if (char === '"') quoted = !quoted
    if (!quoted) {
      if (char === '[' || char === '(' || char === '{') depth += 1
      else if (char === ']' || char === ')' || char === '}') depth -= 1
      else if (char === ',' && depth === 0) {
        args.push(current.trim())
        current = ''
        continue
      }
    }
    current += char
  }
  if (current.trim()) args.push(current.trim())
  return args
}

function parseStyleCommand(command: string): { name: string; args: string[] } | null {
  const match = STYLE_COMMAND_RE.exec(command)
  if (!match) return null
  return { name: match[1].toLowerCase(), args: splitTopLevel(match[2]) }
}

export function isGeoGebraStyleCommand(command: string): boolean {
  return STYLE_COMMAND_RE.test(command)
}

export function isUnsupportedGeoGebraCommand(command: string): boolean {
  return UNSUPPORTED_COMMAND_RE.test(command)
}

function parseColor(args: string[]): [number, number, number] | null {
  if (args.length === 1) {
    const name = args[0].replace(/^["']|["']$/g, '').trim().toLowerCase()
    return NAMED_COLORS[name] ?? null
  }
  if (args.length !== 3) return null
  const values = args.map(Number)
  if (values.some(value => !Number.isFinite(value))) return null
  // The prompt asks for 0–255 integers; older scripts use 0–1 decimals.
  // Any component above 1 means the triplet is already 0–255.
  const scale = values.some(value => value > 1) ? 1 : 255
  return values.map(value =>
    Math.max(0, Math.min(255, Math.round(value * scale)))
  ) as [number, number, number]
}

/** Apply one command. Style commands go through the applet API, not evalCommand. */
export function runGeoGebraCommand(api: GeoGebraCommandAPI, command: string): boolean {
  const style = parseStyleCommand(command)
  if (style) {
    const [object, ...args] = style.args
    if (!object) return api.evalCommand(command)
    if (api.exists && !api.exists(object)) return false

    if ((style.name === 'setcolor' || style.name === 'setcolour') && api.setColor) {
      const rgb = parseColor(args)
      if (rgb) {
        api.setColor(object, ...rgb)
        return true
      }
    }

    if (style.name === 'setlinethickness' && api.setLineThickness && args.length === 1) {
      const value = Number(args[0])
      if (value === -1 || (value >= 1 && value <= 13)) {
        api.setLineThickness(object, value)
        return true
      }
    }

    if (style.name === 'setlinestyle' && args.length === 1) {
      const value = Number(args[0])
      if (Number.isInteger(value) && value >= 0 && value <= 4) {
        // GeoGebra applet API exposes setLineStyle; older builds may not, in
        // which case keep the solid line rather than surfacing a false error.
        api.setLineStyle?.(object, value)
        return true
      }
    }

    if (style.name === 'setpointsize' && api.setPointSize && args.length === 1) {
      const value = Number(args[0])
      if (value >= 1 && value <= 9) {
        api.setPointSize(object, value)
        return true
      }
    }

    if (style.name === 'setfilling' && api.setFilling && args.length === 1) {
      const value = Number(args[0])
      if (Number.isFinite(value) && value >= 0 && value <= 1) {
        api.setFilling(object, value)
        return true
      }
    }
  }
  return api.evalCommand(command)
}

function runSafely(api: GeoGebraCommandAPI, command: string): boolean {
  try {
    return runGeoGebraCommand(api, command)
  } catch {
    return false
  }
}

/**
 * Execute a validated GeoGebra command list.
 *
 * Construction commands may forward-reference objects (`s=Segment[Q,R]` before
 * Q/R exist) because the model does not always emit topological order. Retry
 * only the failed construction commands a few passes, then apply style commands
 * last — by then every object they refer to should exist.
 *
 * Returns failures split by kind so the viewer can distinguish "the figure is
 * incomplete" from "a colour did not apply".
 */
export function executeGeoGebraCommands(
  api: GeoGebraCommandAPI,
  commands: string[],
  maxPasses = 3
): GeoGebraCommandFailure[] {
  const construction: string[] = []
  const style: string[] = []
  for (const command of commands) {
    if (!command.trim() || isUnsupportedGeoGebraCommand(command)) continue
    if (isGeoGebraStyleCommand(command)) style.push(command)
    else construction.push(command)
  }

  const failures: GeoGebraCommandFailure[] = []
  let pending = construction
  for (let pass = 0; pass < maxPasses && pending.length > 0; pass += 1) {
    const next: string[] = []
    for (const command of pending) {
      if (!runSafely(api, command)) next.push(command)
    }
    // Same count means nothing succeeded this pass; retrying identical
    // commands cannot make progress.
    if (next.length === pending.length) break
    pending = next
  }
  for (const command of pending) failures.push({ command, kind: 'construction' })

  for (const command of style) {
    if (!runSafely(api, command)) failures.push({ command, kind: 'style' })
  }
  return failures
}
