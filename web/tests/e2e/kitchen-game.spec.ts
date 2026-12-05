// Fridge Wars, step 1 of the playable round, as the player sees it at 1920 by 1080 with the site's header: the studio
// loads with Rocco at his station and the fridge shut; the fridge opens; items are picked; an allergy is declared;
// Cook starts a round on the kitchen service (practice model, no real model). Screenshots for review go to
// var/kitchen/shots/game-*.png and show-*.png, and the frame statistics (60 fps cap, measured on the target PC at
// 1920 by 1080 and 2560 by 1440) to game-stats.json.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

const repo = fileURLToPath(new URL('../../..', import.meta.url))
const shots = join(repo, 'var/kitchen/shots')
// the specs that play rounds use their own local test player: the gateway allows ten new rounds an hour per player
const account = JSON.parse(readFileSync(join(repo, 'var/kitchen/test-account-2.json'), 'utf8'))
const PICKS = ['tomatoes', 'onion', 'garlic', 'spaghetti', 'cheddar cheese', 'carrots', 'lemons']

const game = (page: Page) => page.evaluate(() => (window as any).__kitchenGame.state())

async function finishOpenRound(page: Page): Promise<void> {
  // a round left cooking by an earlier run must end before a new one can start
  await expect.poll(async () => (await game(page)).phase, { timeout: 180_000, intervals: [2000] }).not.toBe('cooking')
  if ((await game(page)).phase === 'done') {
    await page.getByRole('button', { name: 'Cook again' }).click()
    await expect.poll(async () => (await game(page)).phase, { timeout: 20_000 }).toBe('pick')
  }
  // a draft left by an earlier run: put everything back and clear its allergies
  for (const chip of await page.getByRole('button', { name: /^(Put back|Remove) / }).all()) await chip.click()
  for (const chip of await page.locator('.allergies .chip[aria-pressed="true"]').all()) await chip.click()
  await page.getByLabel('Something else').fill('')
}

test('the player picks from the fridge, declares an allergy and starts a round', async ({ page }) => {
  mkdirSync(shots, { recursive: true })
  await page.setViewportSize({ width: 1920, height: 1080 })
  // signed in through the site's own sign-in page, as a player would
  await page.goto('/login')
  await page.waitForLoadState('networkidle')          // the form is live once the page has hydrated
  await page.waitForTimeout(500)
  await page.getByLabel('Email').fill(account.email)
  await page.getByLabel('Password').fill(account.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 30_000 })
  const started = Date.now()
  await page.goto('/games/kitchen')
  await page.waitForFunction(() => (window as any).__kitchenGame?.ready === true || !!document.querySelector('[role=alert]'),
    null, { timeout: 180_000 })
  const loadSeconds = (Date.now() - started) / 1000
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.locator('.masthead')).toBeVisible()
  // the development server's error toast for another game's file being edited is not part of this page
  await page.addStyleTag({ content: 'nuxt-error-overlay { display: none !important; }' })
  await finishOpenRound(page)

  // the studio with the fridge shut; frame statistics under the 60 cap
  await page.waitForTimeout(1500)
  await page.evaluate(() => (window as any).__kitchenGame.resetStats())
  await page.waitForTimeout(4000)
  const stats = await page.evaluate(() => (window as any).__kitchenGame.stats())
  await page.screenshot({ path: join(shots, 'game-1-fridge-closed.png') })
  expect(stats.frameCap).toBe(60)
  expect(stats.fps).toBeLessThanOrEqual(62)

  // the fridge opens on its spring and the camera goes to it; the fridge panel lists the catalogue
  await page.getByRole('button', { name: 'Open the fridge' }).click()
  await page.waitForTimeout(1800)
  expect((await game(page)).doorOpen).toBe(true)
  await expect(page.getByRole('complementary', { name: 'Your fridge' })).toBeVisible()
  await page.screenshot({ path: join(shots, 'game-2-fridge-open.png') })
  await page.evaluate(() => (window as any).__kitchenGame.resetStats())
  await page.waitForTimeout(3000)
  const open = await page.evaluate(() => (window as any).__kitchenGame.stats())

  for (const name of PICKS) {
    await page.locator('.item', { has: page.locator('.name', { hasText: new RegExp(`^${name}$`) }) }).click()
    await page.waitForTimeout(150)
  }
  await page.locator('.item', { has: page.locator('.name', { hasText: /^peanut butter$/ }) }).hover()
  await page.waitForTimeout(250)
  await page.screenshot({ path: join(shots, 'game-3-picking.png') })
  expect((await game(page)).picked).toHaveLength(PICKS.length)

  // back to the set: the picked food with a model pops onto the worktop; the allergy is declared
  await page.getByRole('button', { name: 'Close the fridge' }).first().click()
  await page.getByRole('button', { name: 'peanuts', exact: true }).click()
  await page.waitForTimeout(2600)
  const before = await game(page)
  expect(before.doorOpen).toBe(false)
  expect(before.allergies).toEqual(['peanuts'])
  expect(before.worktop.length).toBeGreaterThanOrEqual(3)          // tomatoes, carrots, lemons have models
  await page.screenshot({ path: join(shots, 'game-4-allergy-declared.png') })

  // Cook: the round starts on the kitchen service, and its stored events play on the set as a staged show
  const cooked = page.waitForResponse((r) => /\/api\/games\/kitchen\/games\/[^/]+\/cook$/.test(r.url()))
  await page.getByRole('button', { name: 'Cook!' }).click()
  const reply = await cooked
  expect(reply.status()).toBe(202)
  const view = await reply.json()
  expect(view.request.allergies.map((a: any) => a.entry)).toEqual(['peanuts'])
  expect(view.request.ingredients).toHaveLength(PICKS.length)

  // one picture per stage of the show, each taken once its beat has settled on screen
  const beat = async (name: string, test: (s: any) => boolean) => {
    await expect.poll(async () => test(await game(page)), { timeout: 120_000, intervals: [200] }).toBe(true)
    await page.waitForTimeout(900)
    await page.screenshot({ path: join(shots, `show-${name}.png`) })
    return game(page)
  }
  const seen: Record<string, any> = {}
  seen.inspector = await beat('1-ida-inspects', (s) => s.shot === 'inspector')
  seen.chop = await beat('2-rocco-cooks', (s) => s.shot === 'station' && ['chop', 'stir'].includes(s.clips?.chef))
  seen.nutrition = await beat('3-juniper-reviews', (s) => s.shot === 'nutritionist')
  seen.plated = await beat('4-plated', (s) => s.clips?.chef === 'present' && s.shot === 'station')
  seen.verdict = await beat('5-montague-verdict', (s) => s.shot === 'judges')
  // the last beat: everyone in the closing shot; the busiest view, measured under the 60 cap
  await expect.poll(async () => (await game(page)).show?.played?.length > 0 && (await game(page)).shot === 'closing',
    { timeout: 60_000, intervals: [200] }).toBe(true)
  await page.evaluate(() => (window as any).__kitchenGame.resetStats())
  await page.waitForTimeout(2500)
  const busiest = await page.evaluate(() => (window as any).__kitchenGame.stats())
  // the same view at the target PC's screen size (2560 by 1440)
  await page.setViewportSize({ width: 2560, height: 1440 })
  await page.waitForTimeout(500)
  await page.evaluate(() => (window as any).__kitchenGame.resetStats())
  await page.waitForTimeout(2000)
  const busiest1440 = await page.evaluate(() => (window as any).__kitchenGame.stats())
  await page.setViewportSize({ width: 1920, height: 1080 })
  await expect.poll(async () => (await game(page)).showDone, { timeout: 60_000, intervals: [250] }).toBe(true)
  await page.waitForTimeout(600)
  await page.screenshot({ path: join(shots, 'show-6-result.png') })
  const end = await game(page)
  expect(end.phase).toBe('done')
  expect(['served', 'refused']).toContain(end.round)
  for (const key of ['inspector', 'chop', 'nutrition', 'plated', 'verdict']) expect(seen[key].caption?.text).toBeTruthy()
  // the rule on the target PC: 60 fps with the 60 cap in the busiest view, the 95th-percentile frame under 20 ms
  for (const view of [busiest, busiest1440]) {
    expect(view.frameCap).toBe(60)
    expect(view.fps).toBeGreaterThanOrEqual(59)
    expect(view.p95Ms).toBeLessThan(20)
  }
  writeFileSync(join(shots, 'game-stats.json'), JSON.stringify({ loadSeconds, closed: stats, open, busiest, busiest1440, end }, null, 2))

  // the result reached the gateway: the kitchen's board shows this player's row with the dish's points
  const result = page.getByRole('region', { name: /Served!|Not served this time/ })
  await expect(result).toBeVisible()
  await result.getByRole('link', { name: 'See the leaderboard' }).click()
  await page.waitForURL('**/games/kitchen/leaderboard')
  await expect(page.getByRole('heading', { name: 'Fridge Wars leaderboard' })).toBeVisible()
  const me = page.locator('tr.me, .mine')
  await expect(me.first()).toBeVisible({ timeout: 20_000 })
  await page.screenshot({ path: join(shots, 'leaderboard.png') })
})
