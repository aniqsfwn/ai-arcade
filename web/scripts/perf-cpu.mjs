import { chromium } from '@playwright/test'
import { readFileSync } from 'node:fs'
const account = Object.fromEntries(readFileSync(new URL('../../var/dev-test-account.txt', import.meta.url), 'utf8').trim().split('\n').map((l) => l.split('=')))
const browser = await chromium.launch({ channel: 'msedge', headless: false, args: ['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'] })
const page = await browser.newPage({ viewport: { width: 1400, height: 860 } })
await page.goto('http://localhost:3100/login')
await page.evaluate(async ({ email, password }) => fetch('/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email, password }) }), account)
await page.goto('http://localhost:3100/games/mystery?playtest')
await page.getByRole('button', { name: /Enter the library|Resume/ }).click({ timeout: 120_000 })
await page.waitForFunction(() => window.__mm?.debugState().active)
const result = await page.evaluate(async () => {
  const mm = window.__mm
  const views = [['south-west corner to fireplace', [-3.2, -3], [0.5, 1.2, 4]], ['door looking east', [-3.6, -0.2], [4.5, 1.4, -0.5]],
    ['desk close-up', [1.2, -2.6], [2.0, 0.9, -1.6]], ['hall', [-6, 1.2], [-7.5, 1.6, 4]]]
  const out = []
  const inst = mm.instrumentation
  inst.captureFrameTime = true
  for (const [name, [x, z], target] of views) {
    mm.player.body.position.set(x, 0.02, z); mm.debugFace(...target)
    await new Promise((r) => setTimeout(r, 8000))
    const frames = []; let last = performance.now()
    await new Promise((resolve) => { const tick = (now) => { frames.push(now - last); last = now; if (frames.length < 180) requestAnimationFrame(tick); else resolve() }; requestAnimationFrame(tick) })
    frames.sort((a, b) => a - b)
    const avg = frames.reduce((a, b) => a + b, 0) / frames.length
    out.push({ view: name, fps: Math.round(1000 / avg), p95ms: Math.round(frames[Math.floor(frames.length * 0.95)]), cpuMs: +inst.frameTimeCounter.lastSecAverage.toFixed(1),
      draws: inst.drawCallsCounter.current, tris: Math.round(mm.scene.getActiveIndices() / 3), resolution: Math.round(100 / mm.debugState().scale) + '%' })
  }
  return out
})
console.table(result)
await browser.close()
