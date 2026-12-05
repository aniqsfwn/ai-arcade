// Phase 4 playthrough: a new case solved entirely from the 3D client, against the real mystery service.
// Entering the house, examining the body, searching the room, the case files, questioning the butler, the journal,
// and an accusation to a verdict. Every step saves the rendered picture (var/pictures/mystery/case/) and requires it
// to show a scene. The deduction uses only what the player sees: the trace on the body is matched to the suspects'
// descriptions in the journal, the weapon is the one found.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { face, frameStats, gameView, newCase, press, prompt, savePicture, signInPlaytester, visible, walkTo, whoseTrace } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/case/', import.meta.url))
mkdirSync(out, { recursive: true })

async function shot(page: Page, name: string, whole = false) {
  if (whole) await savePicture(`${out}${name}.png`, await page.screenshot())
  const stats = await frameStats(page, whole ? undefined : `${out}${name}.png`)
  expect(visible(stats), `${name}: frame brightness ${JSON.stringify(stats)}`).toBe(true)
}

test('a case is solvable from the 3D client, from entering the house to the verdict', async ({ page }) => {
  test.setTimeout(600_000)
  await signInPlaytester(page)
  await newCase(page) // a fresh case for this run
  await page.goto('/games/mystery?playtest')
  const enter = page.getByRole('button', { name: /Enter the library|Resume/ })
  await enter.waitFor({ timeout: 120_000 })
  await shot(page, '01-loading-done', true)
  await enter.click()
  await page.waitForFunction(() => (window as any).__mm?.debugState().active === true)
  let view = await gameView(page)
  expect(view.murder_room).toBe('library')
  await page.evaluate(() => (window as any).__mm.debugStayHome())
  await shot(page, '02-arrival')

  // The body, by the east shelves. Its footprint (from its meshes) keeps clear of the shelves (from their colliders):
  // no hand reaches in among the books.
  type BodyState = { bounds: { minX: number; maxX: number; minZ: number; maxZ: number }; shelfFront: number;
    focus: number[][]; trace: boolean; traceReady: boolean; weapon: number[] | null }
  const body = () => page.evaluate(() => (window as any).__mm.debugBody() as BodyState)
  const lying = await body()
  expect(lying.shelfFront - lying.bounds.maxX, 'gap between the body and the shelves').toBeGreaterThan(0.08)
  const mid = { x: (lying.bounds.minX + lying.bounds.maxX) / 2, z: (lying.bounds.minZ + lying.bounds.maxZ) / 2 }
  for (const [x, y, z] of lying.focus) {
    expect(y, 'each part examined is on the body, near the floor').toBeGreaterThan(0.03)
    expect(y).toBeLessThan(0.45)
    expect(x).toBeGreaterThan(lying.bounds.minX - 0.01)
    expect(x).toBeLessThan(lying.bounds.maxX + 0.01)
    expect(z).toBeGreaterThan(lying.bounds.minZ - 0.01)
    expect(z).toBeLessThan(lying.bounds.maxZ + 0.01)
  }
  await walkTo(page, 1.5, -0.3, 0.35)
  await walkTo(page, lying.bounds.minX - 0.35, mid.z, 0.3)
  await face(page, mid.x, 0.15, mid.z)
  await expect(prompt(page)).toHaveText(/Examine the body/)
  await shot(page, '03-body-seen')
  // Three examinations, each kneeling and leaning in to a different part; the third finds the trace in the cuff.
  for (const layer of [1, 2, 3]) {
    await face(page, mid.x, 0.15, mid.z)
    await expect(prompt(page)).toHaveText(/Examine the body/)
    await press(page, 'e')
    // Generous waits for the service: on a shared, fully loaded laptop one search has taken 15 s.
    await expect(page.locator('.card h3').last()).toBeVisible({ timeout: 45_000 })
    // The trace is drawn at once, not after its shader compiles (its materials are compiled while the house loads).
    if (layer === 3) await page.waitForFunction(() => (window as any).__mm.debugBody().traceReady, null, { timeout: 1000 })
    await page.waitForTimeout(700)
    await shot(page, `04-body-layer-${layer}`)
    await page.waitForFunction(() => (window as any).__mm.debugState().active && !(window as any).__mm.examining, null, { timeout: 45_000 })
    await page.waitForTimeout(600)
  }
  view = await gameView(page)
  for (const id of ['body_1', 'body_2', 'body_3']) expect(view.clues.map((c) => c.id)).toContain(id)
  expect((await body()).trace, 'the trace lies on the cuff once found').toBe(true)

  // The room: the armchair (where a weapon can be pushed out of sight), the fireplace, the shelves.
  await walkTo(page, 1.5, -0.3, 0.35)
  await walkTo(page, -1.0, 0.2, 0.35)
  await walkTo(page, -1.6, 0.85, 0.3)
  await face(page, -1.6, 0.5, 2.0)
  await expect(prompt(page)).toHaveText(/Search the armchair/)
  await press(page, 'e')
  await page.waitForFunction(() => (window as any).__mm.debugBody().weapon !== null, null, { timeout: 45_000 })
  await page.waitForTimeout(900) // kneeling by what was pulled out from beside the chair
  await shot(page, '05-armchair-searched')
  await page.waitForFunction(() => !(window as any).__mm.examining, null, { timeout: 45_000 })
  view = await gameView(page)
  expect(view.clues.map((c) => c.id), 'the weapon is hidden in the library').toContain('weapon')
  expect((await body()).weapon, 'the weapon lies where it was found').not.toBeNull()

  // Questioning the butler, and showing him the trace from the body.
  await walkTo(page, -2.8, 1.0, 0.35)
  await walkTo(page, -2.9, 2.9, 0.35)
  await page.waitForTimeout(1500)
  const b = await page.evaluate(() => (window as any).__mm.debugCharacter())
  await face(page, b.position[0], 1.5, b.position[2])
  await expect(prompt(page)).toHaveText(/Talk to Arthur Graves/)
  await press(page, 'e')
  const question = page.getByLabel('Your question')
  await question.fill('Where were you when the clock struck ten?')
  await question.press('Enter')
  await expect(question).toBeEnabled({ timeout: 30_000 })
  await shot(page, '06-questioning', true) // with the talk panel: he is framed above it
  const framing = await page.evaluate(() => (window as any).__mm.debugFraming())
  const where = await page.evaluate(() => (window as any).__mm.debugCharacter().position)
  const me = await page.evaluate(() => (window as any).__mm.debugState())
  console.log(`06 framing: crown ${framing.crown.toFixed(3)}, waist ${framing.waist.toFixed(3)}, field of view ` +
    `${framing.fov.toFixed(1)}, him at ${where.map((v: number) => v.toFixed(2)).join(', ')}, detective ${me.x.toFixed(2)}, ${me.z.toFixed(2)}`)
  await page.getByLabel('Evidence to show').selectOption('body_3')
  await page.getByRole('button', { name: 'Show it' }).click()
  await expect(page.locator('.talk .said')).not.toHaveText(/considers/, { timeout: 15_000 })
  await page.waitForTimeout(800)
  await shot(page, '07-evidence-shown', true)
  await page.keyboard.press('Escape')
  await expect(page.locator('.talk')).toHaveCount(0)

  // The journal: evidence, people, the case files (the doctor's note unlocks once the pockets are searched).
  await page.waitForTimeout(400)
  await press(page, 'j')
  const journal = page.locator('.journal')
  await expect(journal).toBeVisible()
  await shot(page, '08-journal-evidence', true)
  await journal.getByRole('button', { name: 'People' }).click()
  await shot(page, '09-journal-people', true)
  await journal.getByRole('button', { name: 'Case files' }).click()
  await page.locator('#files-query').fill('cause of death')
  await journal.getByRole('button', { name: 'Search the files' }).click()
  await expect(journal.locator('.clue h5').first()).toBeVisible({ timeout: 20_000 })
  await shot(page, '10-case-files', true)
  view = await gameView(page)
  expect(view.clues.map((c) => c.id), "the doctor's note is now in the evidence").toContain('coroner')

  // The deduction, from what the journal shows.
  const trace = view.clues.find((c) => c.id === 'body_3')!.text
  const killer = whoseTrace(trace, view.suspects)
  const weaponTitle = view.clues.find((c) => c.id === 'weapon')!.title
  const weapon = view.weapons.find((w) => w.name === weaponTitle)!
  console.log(`deduced: ${killer.name} (trace: ${trace}) with the ${weapon.name}`)

  await journal.getByRole('button', { name: 'Accuse' }).click()
  await journal.locator(`input[name=accused][value=${killer.id}]`).check()
  await journal.locator(`input[name=weapon][value=${weapon.id}]`).check()
  for (const id of ['body_3', 'weapon', 'coroner']) {
    const title = view.clues.find((c) => c.id === id)!.title
    await journal.locator('label.option', { hasText: title }).locator('input[type=checkbox]').check()
  }
  await shot(page, '11-accusation', true)
  await journal.getByRole('button', { name: 'Make the accusation' }).click()
  await expect(journal.getByRole('alertdialog')).toBeVisible({ timeout: 15_000 })
  await shot(page, '12-are-you-sure', true)
  await journal.getByRole('button', { name: 'Yes, accuse' }).click()
  await expect(page.locator('#verdict-title')).toHaveText('Case closed', { timeout: 20_000 })
  await shot(page, '13-verdict', true)
  view = await gameView(page)
  expect(view.status).toBe('solved')
})
