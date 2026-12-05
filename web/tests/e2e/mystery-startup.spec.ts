// The first seconds in the house: the longest frame after "Enter the library", measured from the browser's own
// frame callbacks (they keep running at the screen's rate under any frame cap, so a gap is a real stall).
import { test } from '@playwright/test'
import { signInPlaytester } from './helpers'

test('the first five seconds in the house: longest frame', async ({ page }) => {
  test.setTimeout(180_000)
  await signInPlaytester(page)
  await page.goto('/games/mystery?playtest')
  const enter = page.getByRole('button', { name: /Enter the library|Resume/ })
  await enter.waitFor({ timeout: 120_000 })
  await page.evaluate(() => {
    const w = window as any
    w.__frames = []
    w.__effects = []
    const tick = (t: number) => {
      w.__frames.push(t)
      const engine = w.__mm?.scene?.getEngine?.()
      w.__effects.push(engine ? Object.keys(engine._compiledEffects ?? {}).length : -1)
      w.__heap = w.__heap ?? []
      w.__heap.push((performance as any).memory?.usedJSHeapSize ?? 0)
      w.__size = w.__size ?? []
      w.__size.push(engine ? `${engine.getRenderWidth()}x${engine.getRenderHeight()}` : '')
      if (w.__frames.length < 20_000) requestAnimationFrame(tick)
    }
    requestAnimationFrame(tick)
  })
  const start = await page.evaluate(() => performance.now())
  await enter.click()
  await page.waitForFunction(() => (window as any).__mm?.debugState().active === true)
  await page.waitForTimeout(5500)
  const result = await page.evaluate((start) => {
    const all: number[] = (window as any).__frames
    const effects: number[] = (window as any).__effects
    const first = all.findIndex((t) => t >= start)
    const frames = all.filter((t: number) => t >= start && t <= start + 5000)
    const gaps = frames.slice(1).map((t, i) => t - frames[i]!)
    const longest = Math.max(...gaps)
    const sorted = [...gaps].sort((a, b) => b - a)
    // Shaders compiled during the window, and at which frames (a new shader on screen costs a stall).
    const compiled: { atMs: number; count: number; gapMs: number }[] = []
    for (let i = first + 1; i < first + frames.length; i++) {
      if (effects[i]! > effects[i - 1]!) {
        compiled.push({ atMs: Math.round(all[i]! - start), count: effects[i]! - effects[i - 1]!, gapMs: Math.round(all[i]! - all[i - 1]!) })
      }
    }
    const heap: number[] = (window as any).__heap
    const size: string[] = (window as any).__size
    const worst = gaps.map((g, i) => ({ g, i })).sort((a, b) => b.g - a.g).slice(0, 3).map(({ g, i }) => {
      const k = first + i + 1
      return { gapMs: Math.round(g), atMs: Math.round(all[k]! - start), heapMb: Math.round((heap[k]! - heap[k - 1]!) / 1e5) / 10,
        size: size[k - 1] === size[k] ? size[k] : `${size[k - 1]} -> ${size[k]}` }
    })
    return {
      worst,
      effectsAtEnter: effects[first],
      compiled,
      frames: frames.length,
      longestMs: Math.round(longest * 10) / 10,
      atMs: Math.round(frames[gaps.indexOf(longest)]! - start),
      nextLongestMs: sorted.slice(1, 4).map((g) => Math.round(g)),
      over50ms: gaps.filter((g) => g > 50).length,
    }
  }, start)
  console.log(`first five seconds after Enter: ${JSON.stringify(result)}`)
})
