// Phase 5 look pass: the same views before and after (the library, the study, one conversation), taken from fixed
// places so the two sets can be laid side by side. LOOK_STAGE names the set ('before' or 'after'); pictures go to
// var/pictures/mystery/look/. Also the frame times in each view on this PC (the target since 5 December 2026).
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { enterGame, face, frameStats, press, prompt, savePicture, signInPlaytester, visible, walkTo } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/look/', import.meta.url))
mkdirSync(out, { recursive: true })
const stage = process.env.LOOK_STAGE ?? 'after'

async function shot(page: Page, name: string, whole = false) {
  const path = `${out}${stage}-${name}.png`
  if (whole) await savePicture(path, await page.screenshot())
  const stats = await frameStats(page, whole ? undefined : path)
  expect(visible(stats), `${name}: frame brightness ${JSON.stringify(stats)}`).toBe(true)
  const times = await page.evaluate(() => (window as any).__mm.debugFrameTimes(2000))
  console.log(`${stage} ${name}: brightness ${JSON.stringify(stats)}, frames ${JSON.stringify(times)}`)
}

test('the look pass: library, study and a conversation, from fixed places', async ({ page }) => {
  test.setTimeout(400_000)
  await signInPlaytester(page)
  const created = await page.evaluate(async () => (await fetch('/api/games/mystery/games', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ difficulty: 'easy', murder_room: 'study' }) })).status)
  expect(created, 'a new case (the murder in the study, so its door is open and the library is clear)').toBe(201)
  await enterGame(page)
  await page.evaluate(() => (window as any).__mm.debugStayHome())

  // The library from just inside the hall door: the hearth, the chandelier, the butler and the housemaid.
  await face(page, 2.0, 1.2, 1.8)
  await page.waitForTimeout(1500)
  await shot(page, 'library')
  // Towards the reading desk and the lamps on the east side.
  await walkTo(page, -1.0, -1.6, 0.3)
  await face(page, 3.5, 1.0, 2.5)
  await page.waitForTimeout(800)
  await shot(page, 'library-east')

  // The study from its doorway: the desk, the oil lamp's pool, the window.
  await walkTo(page, 1.0, -0.8, 0.35)
  await walkTo(page, 3.3, -0.85, 0.3)
  await walkTo(page, 3.5, -1.5, 0.25)
  await face(page, 4.5, 1.2, -1.5)
  await expect(prompt(page)).toHaveText(/Open the study door/)
  await press(page, 'e')
  await page.waitForTimeout(1600)
  await walkTo(page, 4.0, -1.5, 0.25)
  await walkTo(page, 4.6, -1.5, 0.25)
  await walkTo(page, 5.3, -1.5, 0.25)
  await face(page, 9.15, 1.0, -1.35)
  await page.waitForTimeout(1200)
  await shot(page, 'study')

  // A conversation with the housemaid, at her place in the library.
  await walkTo(page, 4.6, -1.5, 0.25)
  await walkTo(page, 3.4, -1.0, 0.3)
  await walkTo(page, -1.0, -0.6, 0.3)
  await walkTo(page, -3.4, -0.9, 0.2)
  await page.waitForTimeout(1200)
  const a = await page.evaluate(() => (window as any).__mm.debugCharacter('ada').position as number[])
  await face(page, a[0]!, 1.35, a[2]!)
  await expect(prompt(page)).toHaveText(/Talk to Ada Finn/)
  await press(page, 'e')
  const box = page.getByLabel('Your question')
  await box.fill('What did you see in the hall tonight?')
  await box.press('Enter')
  await expect(box).toBeEnabled({ timeout: 30_000 })
  await page.waitForTimeout(900)
  await shot(page, 'conversation', true)
  await page.keyboard.press('Escape')
})
