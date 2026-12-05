// Every evidence prop the cases can produce (8 weapons, 12 traces), made by the game's own code in the evidence gallery,
// saved for review (var/pictures/mystery/case/props-*.png). Each picture must show a lit scene.
import { expect, test } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { frameStats, signInPlaytester, visible } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/case/', import.meta.url))
mkdirSync(out, { recursive: true })

test('every weapon and trace prop is built and visible', async ({ page }) => {
  await signInPlaytester(page)
  await page.goto('/lab/evidence?bare')
  await page.waitForFunction(() => (window as any).__evidence?.ready === true, null, { timeout: 60_000 })
  const counts = await page.evaluate(() => {
    const scene = (window as any).__evidence.scene
    const roots = scene.transformNodes.map((n: any) => n.name as string)
    return { weapons: roots.filter((n: string) => n.startsWith('weapon-')).length, traces: roots.filter((n: string) => n.startsWith('trace-')).length }
  })
  expect(counts).toEqual({ weapons: 8, traces: 12 })
  for (const view of ['weapons', 'traces']) {
    await page.evaluate((v) => (window as any).__evidence.setView(v), view)
    await page.waitForTimeout(400)
    const stats = await frameStats(page, `${out}props-${view}.png`)
    expect(visible(stats), `${view}: ${JSON.stringify(stats)}`).toBe(true)
  }
})
