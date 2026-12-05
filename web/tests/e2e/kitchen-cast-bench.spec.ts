// The Fridge Wars cast's cost in the engine: the four characters side by side, merged at export, with draw
// calls, triangles and frame time written to var/kitchen/shots/cast-bench-<set>.json. KITCHEN_BENCH_SPLIT=1 also
// measures the models as built, which are only copied into web/public/assets/kitchen/dev/ for that measurement.
import { expect, test } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

const repo = fileURLToPath(new URL('../../..', import.meta.url))
const shots = join(repo, 'var/kitchen/shots')
const account = JSON.parse(readFileSync(join(repo, 'var/kitchen/test-account.json'), 'utf8'))
const sets = process.env.KITCHEN_BENCH_SPLIT === '1' ? ['split', 'merged'] : ['merged']

test('cast bench: draw calls and frame time of the four', async ({ page }) => {
  mkdirSync(shots, { recursive: true })
  await page.setViewportSize({ width: 1920, height: 1080 })
  const login = await page.request.post('/api/auth/login', { data: { email: account.email, password: account.password } })
  expect(login.status()).toBe(200)
  const results: Record<string, any> = {}
  for (const set of sets) {
    await page.goto(`/games/kitchen/cast?set=${set}`)
    await page.waitForFunction(() => (window as any).__kitchenCast?.ready === true || !!document.querySelector('[role=alert]'),
      null, { timeout: 240_000 })
    await expect(page.getByRole('alert')).toHaveCount(0)
    await page.waitForTimeout(3000)
    results[set] = await page.evaluate(() => (window as any).__kitchenCast.measure(6))
    writeFileSync(join(shots, `cast-bench-${set}.json`), JSON.stringify(results[set], null, 2))
    await page.screenshot({ path: join(shots, `cast-bench-${set}.png`) })
  }
  const merged = results.merged
  expect(merged.meshes).toBeLessThanOrEqual(12)
  expect(merged.skinned).toBe(merged.meshes)
  expect(merged.frames).toBeGreaterThan(100)
  if (results.split) expect(merged.drawCalls).toBeLessThan(results.split.drawCalls)
})
