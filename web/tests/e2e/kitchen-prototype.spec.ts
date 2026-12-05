// Fridge Wars phase 2 prototype: render every shot in headed Edge, save full-size pictures for review by eye, reject
// black or blank frames, and record frame timing for the studio shot.
import { expect, test } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import sharp from 'sharp'

const repo = fileURLToPath(new URL('../../..', import.meta.url))
const shots = join(repo, 'var/kitchen/shots')
const account = JSON.parse(readFileSync(join(repo, 'var/kitchen/test-account.json'), 'utf8'))

async function notBlank(file: string) {
  const { channels } = await sharp(file).stats()
  const mean = channels.slice(0, 3).reduce((sum, c) => sum + c.mean, 0) / 3
  const spread = channels.slice(0, 3).reduce((sum, c) => sum + c.stdev, 0) / 3
  expect(mean, `${file} is too dark`).toBeGreaterThan(18)
  expect(spread, `${file} has no detail`).toBeGreaterThan(12)
}

test('prototype shots render and are saved for review', async ({ page }) => {
  mkdirSync(shots, { recursive: true })
  const login = await page.request.post('/api/auth/login', { data: { email: account.email, password: account.password } })
  expect(login.status()).toBe(200)
  await page.goto('/games/kitchen/prototype')
  await page.waitForFunction(() => (window as any).__kitchenProto?.ready === true, null, { timeout: 180_000 })
  const take = async (name: string, shot: string, door = 1) => {
    await page.evaluate(([s, d]) => {
      const proto = (window as any).__kitchenProto
      proto.setDoor(d, true)
      proto.goTo(s, 0)
    }, [shot, door] as const)
    await page.waitForTimeout(1500)
    const file = join(shots, `proto-${name}.png`)
    await page.screenshot({ path: file })
    await notBlank(file)
  }
  await take('studio', 'studio')
  await page.waitForTimeout(5000)
  const stats = await page.evaluate(() => (window as any).__kitchenProto.stats())
  writeFileSync(join(shots, 'proto-stats.json'), JSON.stringify(stats, null, 2))
  await take('station', 'station')
  await take('ingredient', 'ingredient')
  await take('fridge-open', 'fridge', 1)
  await take('fridge-door', 'fridge_door', 1)
  await take('fridge-closed', 'fridge_door', 0)
})
