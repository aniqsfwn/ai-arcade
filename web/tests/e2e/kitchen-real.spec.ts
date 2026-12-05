// Fridge Wars on the real model (a spending limit of at most 40 calls and $0.05 in all). One round per run,
// chosen by KITCHEN_REAL_ROUND (1 to 4); without it the test is skipped, so the suite never calls the model. The
// kitchen service must run with the real model (.env). The test watches the whole show at 1920 by 1080, keeps two or
// three pictures, and records every caption change with its time: the longest wait without a new beat and the time
// from Cook to the verdict come from that log (var/kitchen/shots/real-<n>.json).
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

const repo = fileURLToPath(new URL('../../..', import.meta.url))
const shots = join(repo, 'var/kitchen/shots')
const account = JSON.parse(readFileSync(join(repo, 'var/kitchen/test-account.json'), 'utf8'))
const ROUNDS: Record<string, { label: string, picks: string[], custom: string[], allergies: string[] }> = {
  1: { label: 'a generous pantry, no allergy', picks: ['chicken breast', 'garlic', 'onion', 'spinach', 'mushrooms',
    'cooked rice', 'lemons', 'parsley', 'butter', 'cheddar cheese'], custom: [], allergies: [] },
  2: { label: 'a plain pantry', picks: ['eggs', 'potatoes', 'onion'], custom: [], allergies: [] },
  3: { label: 'a milk allergy the fridge could break', picks: ['butter', 'cheddar cheese', 'greek yoghurt', 'spaghetti',
    'tomatoes', 'garlic', 'spinach'], custom: [], allergies: ['milk'] },
  4: { label: 'an odd mix with a leftover of my own', picks: ['apples', 'ketchup', 'salmon fillet', 'orange juice'],
    custom: ['leftover curry'], allergies: [] },
}
const which = process.env.KITCHEN_REAL_ROUND ?? ''
const game = (page: Page) => page.evaluate(() => (window as any).__kitchenGame.state())

test(`real round ${which}`, async ({ page }) => {
  test.skip(!ROUNDS[which], 'runs only with KITCHEN_REAL_ROUND set, against the real model')
  test.setTimeout(600_000)
  const round = ROUNDS[which]!
  mkdirSync(shots, { recursive: true })
  await page.setViewportSize({ width: 1920, height: 1080 })
  const login = await page.request.post('/api/auth/login', { data: { email: account.email, password: account.password } })
  expect(login.status()).toBe(200)
  await page.goto('/games/kitchen')
  await page.waitForFunction(() => (window as any).__kitchenGame?.ready === true || !!document.querySelector('[role=alert]'),
    null, { timeout: 180_000 })
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.addStyleTag({ content: 'nuxt-error-overlay { display: none !important; }' })
  await expect.poll(async () => (await game(page)).phase, { timeout: 300_000, intervals: [2000] }).not.toBe('cooking')
  if ((await game(page)).phase === 'done') await page.getByRole('button', { name: 'Cook again' }).click()
  await expect.poll(async () => (await game(page)).phase, { timeout: 20_000 }).toBe('pick')
  for (const chip of await page.getByRole('button', { name: /^(Put back|Remove) / }).all()) await chip.click()
  for (const chip of await page.locator('.allergies .chip[aria-pressed="true"]').all()) await chip.click()
  await page.getByLabel('Something else').fill('')

  await page.getByRole('button', { name: 'Open the fridge' }).click()
  for (const name of round.picks) {
    await page.locator('.item', { has: page.locator('.name', { hasText: new RegExp(`^${name}$`) }) }).click()
  }
  for (const name of round.custom) {
    await page.getByLabel('Something not on the shelves?').fill(name)
    await page.getByRole('button', { name: 'Add', exact: true }).click()
  }
  await page.getByRole('button', { name: 'Close the fridge' }).first().click()
  for (const allergy of round.allergies) await page.getByRole('button', { name: allergy, exact: true }).click()
  await page.waitForTimeout(1500)

  // Cook, then log every caption change with its time until the show has ended
  const cooked = page.waitForResponse((r) => /\/api\/games\/kitchen\/games\/[^/]+\/cook$/.test(r.url()))
  const start = Date.now()
  await page.getByRole('button', { name: 'Cook!' }).click()
  expect((await cooked).status()).toBe(202)
  const log: { t: number, who: string, text: string, shot: string, clip: string }[] = []
  const pictures: string[] = []
  let last = ''
  while (Date.now() - start < 420_000) {
    const s = await game(page)
    const key = s.caption ? `${s.caption.who}|${s.caption.text}` : ''
    if (key && key !== last) {
      last = key
      log.push({ t: (Date.now() - start) / 1000, who: s.caption.who, text: s.caption.text, shot: s.shot,
        clip: s.clips?.chef })
      // two pictures during the show: the first real line from the inspector, and the critic's verdict
      const want = (pictures.length === 0 && s.shot === 'inspector' && !s.caption.text.endsWith('…'))
        || (pictures.length === 1 && /out of 10|Not safe|Not in your fridge/.test(s.caption.text))
      if (want) {
        await page.waitForTimeout(700)
        const file = `real-${which}-${pictures.length + 1}.png`
        await page.screenshot({ path: join(shots, file) })
        pictures.push(file)
      }
    }
    if (s.showDone) break
    await page.waitForTimeout(200)
  }
  await page.waitForTimeout(800)
  await page.screenshot({ path: join(shots, `real-${which}-result.png`) })
  const end = await game(page)
  const gaps = log.map((e, i) => (i ? e.t - log[i - 1]!.t : e.t))
  const verdictAt = log.find((e) => /out of 10/.test(e.text))?.t ?? null
  writeFileSync(join(shots, `real-${which}.json`), JSON.stringify({ round: which, label: round.label,
    outcome: end.round, showSeconds: (Date.now() - start) / 1000, cookToVerdict: verdictAt,
    longestWithoutNewBeat: Math.max(...gaps), log, pictures }, null, 2))
  expect(end.showDone).toBe(true)
})
