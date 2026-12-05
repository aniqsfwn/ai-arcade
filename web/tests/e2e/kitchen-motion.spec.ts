// Fridge Wars motion check (the animation rules): one round on the practice
// model, watched at 1920 by 1080, with pictures of what those rules changed and the numbers behind them:
// - the knife and the spoon in Rocco's fist and the plate in his hands, each parented to its socket bone (where each
//   points in the world is read back and compared with the plan);
// - a character's mouth moving while the line is on screen (about six cartoon mouth shapes);
// - the squash-and-stretch takes (each character's vertical scale over the whole show: peak stretch and squash).
// Pictures go to var/kitchen/shots/motion-*.png and the numbers to motion.json. Needs the kitchen service on the
// practice model (LLM_PROVIDER=fake) and the dev server.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

const repo = fileURLToPath(new URL('../../..', import.meta.url))
const shots = join(repo, 'var/kitchen/shots')
const account = JSON.parse(readFileSync(join(repo, 'var/kitchen/test-account-2.json'), 'utf8'))
const PICKS = ['chicken breast', 'garlic', 'onion', 'spinach', 'cooked rice', 'lemons', 'cheddar cheese']
const game = (page: Page) => page.evaluate(() => (window as any).__kitchenGame.state())

test('held props, talking mouths and takes on the practice model', async ({ page }) => {
  test.setTimeout(420_000)
  mkdirSync(shots, { recursive: true })
  await page.setViewportSize({ width: 1920, height: 1080 })
  const login = await page.request.post('/api/auth/login', { data: { email: account.email, password: account.password } })
  expect(login.status()).toBe(200)
  await page.goto('/games/kitchen')
  await page.waitForFunction(() => (window as any).__kitchenGame?.ready === true || !!document.querySelector('[role=alert]'),
    null, { timeout: 180_000 })
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.addStyleTag({ content: 'nuxt-error-overlay { display: none !important; }' })
  await expect.poll(async () => (await game(page)).phase, { timeout: 180_000, intervals: [2000] }).not.toBe('cooking')
  if ((await game(page)).phase === 'done') await page.getByRole('button', { name: 'Cook again' }).click()
  await expect.poll(async () => (await game(page)).phase, { timeout: 20_000 }).toBe('pick')
  for (const chip of await page.getByRole('button', { name: /^(Put back|Remove) / }).all()) await chip.click()
  for (const chip of await page.locator('.allergies .chip[aria-pressed="true"]').all()) await chip.click()
  await page.getByRole('button', { name: 'Open the fridge' }).click()
  for (const name of PICKS) {
    await page.locator('.item', { has: page.locator('.name', { hasText: new RegExp(`^${name}$`) }) }).click()
  }
  await page.getByRole('button', { name: 'Close the fridge' }).first().click()
  await page.getByRole('button', { name: 'milk', exact: true }).click()
  await page.waitForTimeout(1500)
  await page.getByRole('button', { name: 'Cook!' }).click()

  const seen: Record<string, unknown> = {}
  const stretch: Record<string, { most: number; least: number }> = {}
  const curve: { t: number; who: string; y: number }[] = []
  const start = Date.now()
  const shoot = async (name: string, why: string, s: any) => {
    await page.screenshot({ path: join(shots, `motion-${name}.png`) })
    seen[name] = { why, at: (Date.now() - start) / 1000, shot: s.shot, caption: s.caption, held: s.held,
      clips: s.clips, mouth: s.mouth, stretch: s.stretch }
  }
  while (Date.now() - start < 300_000) {
    const s = await game(page)
    const t = (Date.now() - start) / 1000
    for (const [who, y] of Object.entries(s.stretch ?? {}) as [string, number][]) {
      const r = (stretch[who] ??= { most: 1, least: 1 })
      r.most = Math.max(r.most, y)
      r.least = Math.min(r.least, y)
      if (Math.abs(y - 1) > 0.005) curve.push({ t, who, y })
    }
    if (!seen['1-knife'] && s.clips?.chef === 'chop' && s.shot === 'station') {
      await page.waitForTimeout(600)
      await shoot('1-knife', 'the knife in his right fist, parented to socket_knife', await game(page))
    } else if (!seen['2-spoon'] && s.clips?.chef === 'stir' && s.shot === 'station') {
      await page.waitForTimeout(600)
      await shoot('2-spoon', 'the spoon in his right fist, parented to socket_spoon', await game(page))
    } else if (!seen['3-talk'] && ['inspector', 'nutritionist', 'critic'].includes(s.shot)
      && Object.values(s.mouth ?? {}).some((m) => m)) {
      await shoot('3-talk', 'a mouth shape held while the line is on screen', s)
    } else if (!seen['4-take'] && s.shot !== 'wide' && Object.values(s.stretch ?? {}).some((y: any) => Math.abs(y - 1) > 0.1)) {
      await shoot('4-take', 'a squash-and-stretch take at its peak', s)
    } else if (!seen['5-plate'] && s.clips?.chef === 'present' && (s.shown ?? []).includes('plate')) {
      await page.waitForTimeout(700)
      await shoot('5-plate', 'the plate in his hands, under his left hand socket', await game(page))
    } else if (!seen['6-tasting'] && s.tasting !== null && s.tasting >= 1.15) {
      await shoot('6-tasting', 'Montague tasting: the dish on the desk, the fork at his mouth', s)
    } else if (!seen['7-verdict'] && s.shot === 'judges' && /out of 10/.test(s.caption?.text ?? '')) {
      await page.waitForTimeout(900)
      await shoot('7-verdict', 'the score and his reaction, level camera at the judges', await game(page))
    }
    if (s.show?.finished || s.showDone) break
    await page.waitForTimeout(80)
  }
  // the end of the round: the closing shot with the result card
  await expect.poll(async () => (await game(page)).showDone, { timeout: 60_000 }).toBe(true)
  await page.waitForTimeout(1500)
  await shoot('8-closing', 'the closing shot and the result card (an allergy was declared)', await game(page))
  writeFileSync(join(shots, 'motion.json'), JSON.stringify({ seen, stretch, curve: curve.slice(0, 400) }, null, 2))
  expect(Object.keys(seen)).toEqual(expect.arrayContaining(['1-knife', '3-talk']))
})
