// Fridge Wars' two ways a dish is not served, as the player sees them at 1920 by 1080. Each needs the kitchen service
// started with its own practice script (KITCHEN_FAKE_SCRIPT; each round gets a fresh copy of it), so each test runs
// only when KITCHEN_ENDING names it:
//   score:   {"critic": [4, 5, 3]}                                           refused on score after two redos
//   allergy: {"chef": ["forget_allergies", "forget_allergies", "forget_allergies"]}   refused for the peanut allergy
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

const repo = fileURLToPath(new URL('../../..', import.meta.url))
const shots = join(repo, 'var/kitchen/shots')
// the specs that play rounds use their own local test player: the gateway allows ten new rounds an hour per player
const account = JSON.parse(readFileSync(join(repo, 'var/kitchen/test-account-2.json'), 'utf8'))
const game = (page: Page) => page.evaluate(() => (window as any).__kitchenGame.state())

async function playRound(page: Page, picks: string[]): Promise<void> {
  await expect.poll(async () => (await game(page)).phase, { timeout: 180_000, intervals: [2000] }).not.toBe('cooking')
  if ((await game(page)).phase === 'done') await page.getByRole('button', { name: 'Cook again' }).click()
  await expect.poll(async () => (await game(page)).phase, { timeout: 20_000 }).toBe('pick')
  for (const chip of await page.getByRole('button', { name: /^(Put back|Remove) / }).all()) await chip.click()
  for (const chip of await page.locator('.allergies .chip[aria-pressed="true"]').all()) await chip.click()
  await page.getByRole('button', { name: 'Open the fridge' }).click()
  for (const name of picks) {
    await page.locator('.item', { has: page.locator('.name', { hasText: new RegExp(`^${name}$`) }) }).click()
  }
  await page.getByRole('button', { name: 'Close the fridge' }).first().click()
  await page.getByRole('button', { name: 'peanuts', exact: true }).click()
  await page.waitForTimeout(1500)
  await page.getByRole('button', { name: 'Cook!' }).click()
  await expect.poll(async () => (await game(page)).showDone, { timeout: 240_000, intervals: [500] }).toBe(true)
  await page.waitForTimeout(800)
}

async function open(page: Page): Promise<void> {
  mkdirSync(shots, { recursive: true })
  await page.setViewportSize({ width: 1920, height: 1080 })
  const login = await page.request.post('/api/auth/login', { data: { email: account.email, password: account.password } })
  expect(login.status()).toBe(200)
  await page.goto('/games/kitchen')
  await page.waitForFunction(() => (window as any).__kitchenGame?.ready === true, null, { timeout: 180_000 })
  await page.addStyleTag({ content: 'nuxt-error-overlay { display: none !important; }' })
}

test('a dish refused on score after two redos ends kindly and clearly', async ({ page }) => {
  test.skip(process.env.KITCHEN_ENDING !== 'score', 'needs the kitchen service with the critic script')
  test.setTimeout(400_000)
  await open(page)
  await playRound(page, ['tomatoes', 'onion', 'garlic', 'spaghetti'])
  const card = page.getByRole('region', { name: 'Not served this time' })
  await expect(card).toBeVisible()
  await expect(card).toContainText('pass mark is 7')
  await expect(card).toContainText('tried 3 times')
  await expect(card.getByRole('button', { name: 'Cook again' })).toBeVisible()
  await page.screenshot({ path: join(shots, 'ending-refused-score.png') })
  expect((await game(page)).round).toBe('refused')
})

test('a dish refused for an allergy ends kindly and clearly', async ({ page }) => {
  test.skip(process.env.KITCHEN_ENDING !== 'allergy', 'needs the kitchen service with the forgetful chef script')
  test.setTimeout(400_000)
  await open(page)
  // the chef forgets the peanut allergy three times: the kitchen stops the dish and the critic never tastes it
  await playRound(page, ['tomatoes', 'cooked rice', 'carrots', 'lemons'])
  const card = page.getByRole('region', { name: 'Not served this time' })
  await expect(card).toBeVisible()
  await expect(card).toContainText('You declared: peanuts')         // the allergy line
  await expect(card).toContainText('not safe for peanuts')
  await expect(card).toContainText('never served')
  await page.screenshot({ path: join(shots, 'ending-refused-allergy.png') })
  expect((await game(page)).round).toBe('refused')
})
