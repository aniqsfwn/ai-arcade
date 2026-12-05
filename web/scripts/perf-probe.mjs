// Finds what costs frame time in the library: measures FPS from a fixed view with features switched off one by one.
// Usage (servers running): node scripts/perf-probe.mjs
import { chromium } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const repo = fileURLToPath(new URL('../..', import.meta.url))
const base = process.env.ARCADE_URL ?? 'http://localhost:3100'
const account = Object.fromEntries(readFileSync(`${repo}/var/dev-test-account.txt`, 'utf8').trim().split('\n').map((l) => l.split('=')))
const browser = await chromium.launch({ channel: 'msedge', headless: false,
  args: ['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'] })
const page = await browser.newPage({ viewport: { width: 1400, height: 860 } })
await page.goto(`${base}/login`)
await page.evaluate(async ({ email, password }) => fetch('/api/auth/login', { method: 'POST',
  headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email, password }) }), account)
await page.goto(`${base}/games/mystery?playtest`)
await page.getByRole('button', { name: /Enter the library|Resume/ }).click({ timeout: 120_000 })
await page.waitForFunction(() => window.__mm?.debugState().active)

const measure = (label) => page.evaluate(async (name) => {
  const mm = window.__mm
  await new Promise((r) => setTimeout(r, 1200))
  const frames = []
  let last = performance.now()
  await new Promise((resolve) => {
    const tick = (now) => { frames.push(now - last); last = now; if (frames.length < 150) requestAnimationFrame(tick); else resolve() }
    requestAnimationFrame(tick)
  })
  frames.sort((a, b) => a - b)
  const avg = frames.reduce((a, b) => a + b, 0) / frames.length
  return { name, fps: Math.round(1000 / avg), p95: Math.round(frames[Math.floor(frames.length * 0.95)]),
    draws: mm.instrumentation.drawCallsCounter.current, tris: Math.round(mm.scene.getActiveIndices() / 3) }
}, label)

const run = (code) => page.evaluate(code)
const results = []
await run(() => { const mm = window.__mm; mm.player.body.position.set(-3.2, 0.02, -3); mm.debugFace(0.5, 1.2, 4) })
results.push(await measure('balanced, everything on'))
await run(() => { window.__mm.scene.particleSystems.forEach((p) => p.stop()) })
results.push(await measure('fire particles off'))
await run(() => { window.__mm.library.moon.shadowEnabled = false })
results.push(await measure('moon shadows off'))
await run(() => { window.__mm.scene.environmentTexture = null })
results.push(await measure('environment reflections off'))
await run(() => { for (const n of ['chandelier', 'desk-lamp', 'sconce']) window.__mm.scene.getLightByName(n)?.setEnabled(false) })
results.push(await measure('chandelier, lamp, sconce off'))
await run(() => { window.__mm.scene.getLightByName('fire')?.setEnabled(false) })
results.push(await measure('fire light off too'))
await run(() => { for (const m of window.__mm.scene.materials) { if (m.bumpTexture) m.bumpTexture = null } })
results.push(await measure('normal maps off'))
await run(() => { window.__mm.scene.imageProcessingConfiguration.vignetteEnabled = false })
results.push(await measure('vignette off'))
await run(() => { window.__mm.engine.setHardwareScalingLevel(2) })
results.push(await measure('half resolution'))
console.table(results)
await browser.close()
