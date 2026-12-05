// Splits frame time into CPU (Babylon's own work) and GPU (timer queries) for the worst view, with a few remedies.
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
const out = await page.evaluate(async () => {
  const { EngineInstrumentation } = await import('/_nuxt/' + [...document.scripts].map((s) => s.src).find((s) => false) ?? '').catch(() => ({}))
  const mm = window.__mm
  mm.adaptResolution = () => {} // hold the scale fixed while measuring
  mm.engine.setHardwareScalingLevel(1.25)
  mm.player.body.position.set(-3.2, 0.02, -3); mm.debugFace(0.5, 1.2, 4)
  const gl = mm.engine._gl
  const ext = gl.getExtension('EXT_disjoint_timer_query_webgl2')
  const sample = async (label) => {
    await new Promise((r) => setTimeout(r, 2500))
    const gpu = []
    const cpu = []
    const frames = []
    let last = performance.now()
    const obs = mm.scene.onBeforeRenderObservable.add(() => { obs.t0 = performance.now(); if (ext && !obs.q) { obs.q = gl.createQuery(); gl.beginQuery(ext.TIME_ELAPSED_EXT, obs.q) } })
    const obs2 = mm.scene.onAfterRenderObservable.add(() => { cpu.push(performance.now() - obs.t0); if (ext && obs.q && !obs.ended) { gl.endQuery(ext.TIME_ELAPSED_EXT); obs.ended = true } })
    await new Promise((resolve) => { const tick = (now) => { frames.push(now - last); last = now
      if (ext && obs.q && obs.ended && gl.getQueryParameter(obs.q, gl.QUERY_RESULT_AVAILABLE)) { gpu.push(gl.getQueryParameter(obs.q, gl.QUERY_RESULT) / 1e6); gl.deleteQuery(obs.q); obs.q = null; obs.ended = false }
      if (frames.length < 120) requestAnimationFrame(tick); else resolve() }; requestAnimationFrame(tick) })
    mm.scene.onBeforeRenderObservable.remove(obs); mm.scene.onAfterRenderObservable.remove(obs2)
    const avg = (a) => a.length ? +(a.reduce((x, y) => x + y, 0) / a.length).toFixed(1) : null
    return { label, fps: Math.round(1000 / avg(frames)), cpuMs: avg(cpu), gpuMs: avg(gpu), gpuSamples: gpu.length }
  }
  const results = []
  mm.engine.setHardwareScalingLevel(1.4)
  results.push(await sample('71% wide view'))
  results.push(await sample('71% wide view, again'))
  document.querySelectorAll('.status,.objective,.messages,.reticle,.prompt,header').forEach((e) => { e.style.display = 'none' })
  results.push(await sample('71%, HTML overlay hidden'))
  mm.scene.particleSystems.forEach((p) => p.stop())
  results.push(await sample('71%, overlay hidden, no fire'))
  mm.debugFace(-4.5, 1.4, 3.8)
  results.push(await sample('71%, looking at the bare west wall'))
  mm.debugFace(0.5, 4.2, 0.5)
  results.push(await sample('71%, looking at the ceiling'))
  return { timerQuery: Boolean(ext), results }
})
console.log('timer queries:', out.timerQuery); console.table(out.results)
await browser.close()
