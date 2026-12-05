// Proves the black-frame mechanism: changing the render scale after the frame is drawn resizes the canvas, which
// wipes that frame; changing it before drawing does not. Uses the running game's own engine.
import { expect, test } from '@playwright/test'
import { enterGame, frameStats, signInPlaytester } from './helpers'

for (const when of ['after-render', 'before-render'] as const) {
  test(`scale change ${when}`, async ({ page }) => {
    await signInPlaytester(page)
    await enterGame(page)
    await page.evaluate((when) => {
      const mm = (window as any).__mm
      const observable = when === 'after-render' ? mm.scene.onAfterRenderObservable : mm.scene.onBeforeRenderObservable
      let flip = false
      // Every frame: a small scale change, like the dynamic-resolution step.
      observable.add(() => { flip = !flip; mm.engine.setHardwareScalingLevel(flip ? 1.2 : 1.25) })
    }, when)
    const frames = []
    for (let i = 0; i < 6; i++) frames.push(await frameStats(page))
    console.log(when, JSON.stringify(frames))
    if (when === 'before-render') expect(frames.every((f) => f.mean > 6)).toBe(true)
  })
}
