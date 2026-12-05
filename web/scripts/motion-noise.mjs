// Tremor gate for a character's clips (pelvis, spine, neck and head), measured on a glTF document's channels sampled
// evenly at the clips' 30 frames a second (so a file whose keys were thinned out measures like the export).
// For each channel: the mean step between neighbouring frames, the mean change of that step, their ratio and how often
// the direction reverses. A smooth motion changes its step much less than the step itself; capture tremor changes it
// as much or more and reverses at a large share of frames (a zig-zag at the frame rate). Also reports each bone's range
// (largest turn away from its mean pose), to judge how lively a standing clip is.
// Usage: node scripts/motion-noise.mjs <file.glb>   (exit code 1 when a channel is over the limits)

export const WATCHED = ['pelvis', 'spine_01', 'spine_02', 'spine_03', 'neck_01', 'head']
export const LIMITS = { ratio: 0.6, reversals: 0.2, popDegrees: 20 }

const qmul = (a, b) => [ // x, y, z, w
  a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
  a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
  a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
  a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2],
]
const qinv = (q) => [-q[0], -q[1], -q[2], q[3]]
/** A rotation as axis times angle, in degrees. */
function rotvec(q) {
  let [x, y, z, w] = q
  if (w < 0) [x, y, z, w] = [-x, -y, -z, -w]
  const s = Math.hypot(x, y, z)
  if (s < 1e-9) return [0, 0, 0]
  const angle = (2 * Math.atan2(s, w) * 180) / Math.PI
  return [(x / s) * angle, (y / s) * angle, (z / s) * angle]
}
const norm = (v) => Math.hypot(...v)
const dot = (a, b) => a.reduce((sum, x, i) => sum + x * b[i], 0)

/** The clips are made at 30 frames a second; every channel is measured at that rate. */
export const FPS = 30

function slerp(a, b, t) {
  let d = dot(a, b)
  const c = d < 0 ? b.map((x) => -x) : b
  d = Math.abs(d)
  if (d > 0.9995) {
    const q = a.map((x, k) => x + (c[k] - x) * t)
    return q.map((x) => x / norm(q))
  }
  const angle = Math.acos(Math.min(1, d))
  const s = Math.sin(angle)
  const wa = Math.sin((1 - t) * angle) / s
  const wb = Math.sin(t * angle) / s
  return a.map((x, k) => wa * x + wb * c[k])
}

/**
 * A channel's values at even steps of 1/FPS s, interpolated the way the glTF sampler says. The exported clips have
 * a key on every frame, but the browser build thins them out (resample drops keys that a straight line between
 * neighbours already gives), and steps between unevenly spaced keys cannot be compared with each other.
 */
function evenly(channel) {
  const sampler = channel.getSampler()
  const interpolation = sampler.getInterpolation()
  if (interpolation === 'CUBICSPLINE') throw new Error('motion-noise: cubic-spline channels are not supported')
  const times = sampler.getInput().getArray()
  const output = sampler.getOutput()
  const width = output.getElementSize()
  const key = (i) => output.getElement(i, new Array(width))
  const rotation = channel.getTargetPath() === 'rotation'
  const first = times[0]
  const count = Math.round((times[times.length - 1] - first) * FPS) + 1
  const values = []
  let i = 0
  for (let k = 0; k < count; k++) {
    const t = first + k / FPS
    while (i < times.length - 2 && times[i + 1] <= t) i++
    if (times.length === 1 || t <= times[i]) { values.push(key(i)); continue }
    if (t >= times[i + 1]) { values.push(key(i + 1)); continue }
    if (interpolation === 'STEP') { values.push(key(i)); continue }
    const f = (t - times[i]) / (times[i + 1] - times[i])
    const a = key(i)
    const b = key(i + 1)
    values.push(rotation ? slerp(a, b, f) : a.map((x, n) => x + (b[n] - x) * f))
  }
  return values
}

function measure(values, kind) {
  const steps = []
  for (let i = 1; i < values.length; i++) {
    steps.push(kind === 'rotation' ? rotvec(qmul(qinv(values[i - 1]), values[i]))
      : values[i].map((x, k) => (x - values[i - 1][k]) * 1000))
  }
  const size = steps.map(norm)
  let change = 0
  let flips = 0
  for (let i = 1; i < steps.length; i++) {
    change += norm(steps[i].map((x, k) => x - steps[i - 1][k]))
    if (dot(steps[i], steps[i - 1]) < 0 && size[i] > 1e-4 && size[i - 1] > 1e-4) flips++
  }
  const step = size.reduce((a, b) => a + b, 0) / Math.max(1, size.length)
  const changeMean = change / Math.max(1, steps.length - 1)
  let range = 0
  if (kind === 'rotation') {
    const mean = values.reduce((acc, q) => acc.map((x, k) => x + (dot(q, values[0]) < 0 ? -q[k] : q[k])), [0, 0, 0, 0])
    const m = mean.map((x) => x / norm(mean))
    for (const q of values) range = Math.max(range, norm(rotvec(qmul(qinv(m), q))))
  }
  return { step, change: changeMean, ratio: step > 1e-6 ? changeMean / step : 0, reversals: flips / Math.max(1, steps.length - 1), range }
}

/**
 * Rows for every watched channel of every clip in a glTF-Transform document, and for each clip a row with the largest
 * turn of any bone between two neighbouring keys: a pop (a knee snapping straight in one key) is not noise, but it
 * shakes the figure just the same.
 */
export function motionNoise(document) {
  const rows = []
  for (const animation of document.getRoot().listAnimations()) {
    let pop = { node: '', size: 0 }
    for (const channel of animation.listChannels()) {
      if (channel.getTargetPath() !== 'rotation') continue
      let previous = null
      for (const q of evenly(channel)) {
        if (previous) {
          const size = norm(rotvec(qmul(qinv(previous), q)))
          if (size > pop.size) pop = { node: channel.getTargetNode()?.getName() ?? '?', size }
        }
        previous = q
      }
    }
    rows.push({ clip: animation.getName(), node: pop.node, kind: 'largest key', keys: 0, step: pop.size, change: 0, ratio: 0,
      reversals: 0, range: 0, pass: pop.size < LIMITS.popDegrees })
    for (const channel of animation.listChannels()) {
      const node = channel.getTargetNode()?.getName()
      const kind = channel.getTargetPath()
      if (!WATCHED.includes(node) || (kind !== 'rotation' && !(kind === 'translation' && node === 'pelvis'))) continue
      const keys = channel.getSampler().getOutput().getCount()
      const values = evenly(channel)
      if (values.length < 4) continue
      const m = measure(values, kind)
      const pass = m.ratio < LIMITS.ratio && m.reversals < LIMITS.reversals
      rows.push({ clip: animation.getName(), node, kind, keys, ...m, pass })
    }
  }
  return rows
}

export function printTable(rows) {
  console.log(`clip        bone       channel      keys  step  change  ratio  reversals  range   (limits: ratio < ${LIMITS.ratio}, reversals < ${LIMITS.reversals * 100}%)`)
  for (const r of rows) {
    if (r.kind === 'largest key') {
      console.log(`${r.clip.padEnd(11)} ${r.node.padEnd(10)} largest single key turn ${r.step.toFixed(1)} deg (limit ${LIMITS.popDegrees})  ${r.pass ? '' : 'OVER'}`)
      continue
    }
    const unit = r.kind === 'rotation' ? 'deg' : 'mm '
    console.log(`${r.clip.padEnd(11)} ${r.node.padEnd(10)} ${r.kind.padEnd(11)} ${String(r.keys).padStart(5)} ${r.step.toFixed(2).padStart(5)} ${r.change.toFixed(2).padStart(6)} ${unit}` +
      ` ${r.ratio.toFixed(2).padStart(5)} ${(r.reversals * 100).toFixed(0).padStart(8)}%  ${r.kind === 'rotation' ? r.range.toFixed(1).padStart(5) + ' deg' : ''}  ${r.pass ? '' : 'OVER'}`)
  }
}

if (import.meta.url === `file://${process.argv[1]?.replaceAll('\\', '/').replace(/^([A-Za-z]):/, '/$1:')}` || process.argv[1]?.endsWith('motion-noise.mjs')) {
  const { NodeIO } = await import('@gltf-transform/core')
  const { ALL_EXTENSIONS } = await import('@gltf-transform/extensions')
  const document = await new NodeIO().registerExtensions(ALL_EXTENSIONS).read(process.argv[2])
  const rows = motionNoise(document)
  printTable(rows)
  process.exit(rows.every((r) => r.pass) ? 0 : 1)
}
