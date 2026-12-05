// Shared description of the engine benchmark scene, so Babylon.js and TresJS (Three.js) draw the same thing.
// A 9 x 8 m library: plaster walls, plank floor, 600 instanced books, 40 detailed props, one shadow-casting
// spot light, four flickering candle lights, fog, and a scripted first-person walk at 1.4 m/s.

export const ROOM = { width: 9, depth: 8, height: 4.2 }
export const BOOKS = 600
export const PROPS = 40
export const CANDLES = [
  [-3.6, 1.1, -3.2], [3.6, 1.1, -3.2], [-3.6, 1.1, 3.2], [3.6, 1.1, 3.2],
] as const
export const WARMUP_MS = 2000
export const MEASURE_MS = 10000
export const EYE_HEIGHT = 1.65
export const WALK_SPEED = 1.4

/** Deterministic pseudo-random numbers, so both engines place the same books and props. */
export function seeded(seed: number) {
  let s = seed >>> 0
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0
    return s / 2 ** 32
  }
}

export interface Book { x: number; y: number; z: number; w: number; h: number; d: number; ry: number; color: [number, number, number] }

export function books(): Book[] {
  const rand = seeded(7)
  const spines: [number, number, number][] = [[0.35, 0.08, 0.07], [0.12, 0.2, 0.14], [0.45, 0.32, 0.12], [0.1, 0.12, 0.25], [0.3, 0.25, 0.2]]
  const result: Book[] = []
  const shelves = [-1, 1] // along the two long walls
  for (let i = 0; i < BOOKS; i++) {
    const wall = shelves[i % 2]!
    const row = Math.floor(i / 2) % 6
    const column = Math.floor(i / 12)
    const h = 0.22 + rand() * 0.12
    result.push({
      x: -4 + column * 0.16 + rand() * 0.02,
      y: 0.35 + row * 0.55 + h / 2,
      z: wall * (ROOM.depth / 2 - 0.25),
      w: 0.04 + rand() * 0.04,
      h,
      d: 0.18,
      ry: (rand() - 0.5) * 0.08,
      color: spines[Math.floor(rand() * spines.length)]!,
    })
  }
  return result
}

export interface Prop { x: number; y: number; z: number; scale: number; color: [number, number, number] }

export function props(): Prop[] {
  const rand = seeded(11)
  return Array.from({ length: PROPS }, () => ({
    x: (rand() - 0.5) * 6.5,
    y: 0.9 + rand() * 0.2,
    z: (rand() - 0.5) * 4,
    scale: 0.08 + rand() * 0.06,
    color: [0.55 + rand() * 0.2, 0.42, 0.22] as [number, number, number],
  }))
}

/** Where the walking camera is at time t (seconds), and where it looks. */
export function walk(t: number) {
  const rx = 2.8
  const rz = 2.2
  const perimeter = Math.PI * (3 * (rx + rz) - Math.sqrt((3 * rx + rz) * (rx + 3 * rz)))
  const angle = (t * WALK_SPEED / perimeter) * Math.PI * 2
  const ahead = angle + 0.5
  return {
    position: [rx * Math.cos(angle), EYE_HEIGHT + Math.sin(t * 6.5) * 0.012, rz * Math.sin(angle)] as const,
    target: [rx * 0.6 * Math.cos(ahead), EYE_HEIGHT - 0.1, rz * 0.6 * Math.sin(ahead)] as const,
  }
}

/** Plaster and plank textures drawn on a canvas, so the benchmark needs no downloaded assets. */
export function proceduralTexture(kind: 'plaster' | 'planks', size = 1024): HTMLCanvasElement {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = size
  const g = canvas.getContext('2d')!
  const rand = seeded(kind === 'plaster' ? 3 : 5)
  if (kind === 'plaster') {
    g.fillStyle = '#b9ae98'
    g.fillRect(0, 0, size, size)
    for (let i = 0; i < 9000; i++) {
      const shade = 150 + rand() * 60
      g.fillStyle = `rgba(${shade},${shade - 8},${shade - 22},0.08)`
      g.fillRect(rand() * size, rand() * size, 2 + rand() * 18, 2 + rand() * 18)
    }
  } else {
    const plank = size / 8
    for (let row = 0; row < 8; row++) {
      const base = 70 + rand() * 25
      g.fillStyle = `rgb(${base + 30},${base},${base - 25})`
      g.fillRect(0, row * plank, size, plank - 3)
      g.fillStyle = 'rgba(0,0,0,0.6)'
      g.fillRect(0, row * plank + plank - 3, size, 3)
      for (let grain = 0; grain < 60; grain++) {
        g.fillStyle = `rgba(30,15,5,${0.05 + rand() * 0.08})`
        g.fillRect(0, row * plank + rand() * plank, size, 1 + rand() * 2)
      }
    }
  }
  return canvas
}

export interface BenchResult {
  engine: string
  startupMs: number
  frames: number
  avgMs: number
  p50Ms: number
  p95Ms: number
  worstMs: number
  fps: number
  cpuAvgMs: number
  drawCalls: number
  triangles: number
  heapMB: number | null
  gpu: string
  resolution: string
}

/** Collects frame times after a warm-up and summarises them. */
export class FrameRecorder {
  private readonly started = performance.now()
  private last = 0
  private readonly deltas: number[] = []
  private readonly cpu: number[] = []
  private resolveDone!: () => void
  readonly done = new Promise<void>((resolve) => { this.resolveDone = resolve })

  frame(cpuMs: number) {
    const now = performance.now()
    const elapsed = now - this.started
    if (this.last && elapsed > WARMUP_MS && elapsed <= WARMUP_MS + MEASURE_MS) {
      this.deltas.push(now - this.last)
      this.cpu.push(cpuMs)
    }
    this.last = now
    if (elapsed > WARMUP_MS + MEASURE_MS) this.resolveDone()
  }

  summary(): Pick<BenchResult, 'frames' | 'avgMs' | 'p50Ms' | 'p95Ms' | 'worstMs' | 'fps' | 'cpuAvgMs'> {
    const sorted = [...this.deltas].sort((a, b) => a - b)
    const pick = (q: number) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))] ?? 0
    const avg = sorted.reduce((a, b) => a + b, 0) / Math.max(1, sorted.length)
    const round = (n: number) => Math.round(n * 100) / 100
    return {
      frames: sorted.length,
      avgMs: round(avg),
      p50Ms: round(pick(0.5)),
      p95Ms: round(pick(0.95)),
      worstMs: round(sorted[sorted.length - 1] ?? 0),
      fps: round(1000 / Math.max(avg, 0.001)),
      cpuAvgMs: round(this.cpu.reduce((a, b) => a + b, 0) / Math.max(1, this.cpu.length)),
    }
  }
}

export function gpuName(gl: WebGLRenderingContext | WebGL2RenderingContext | null): string {
  if (!gl) return 'unknown'
  const info = gl.getExtension('WEBGL_debug_renderer_info')
  return info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : String(gl.getParameter(gl.RENDERER))
}

export function heapMB(): number | null {
  const memory = (performance as unknown as { memory?: { usedJSHeapSize: number } }).memory
  return memory ? Math.round(memory.usedJSHeapSize / 1048576) : null
}
