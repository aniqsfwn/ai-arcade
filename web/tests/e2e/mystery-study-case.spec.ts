// Phase 5, first checkpoint: a case whose murder happened in the study, solved from the 3D client. The study is not
// locked (the master died in it); the body lies on the study floor between the door and the writing desk; the weapon
// was pushed out of sight in the library next door; the doctor's note in the case files names the cause. The
// deduction uses only what the player sees, as in mystery-case.spec.ts. Pictures go to var/pictures/mystery/study/.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { face, frameStats, gameView, newCase, press, prompt, savePicture, signInPlaytester, state, visible, walkTo, whoseTrace } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/study/', import.meta.url))
mkdirSync(out, { recursive: true })

async function shot(page: Page, name: string, whole = false) {
  if (whole) await savePicture(`${out}${name}.png`, await page.screenshot())
  const stats = await frameStats(page, whole ? undefined : `${out}${name}.png`)
  expect(visible(stats), `${name}: frame brightness ${JSON.stringify(stats)}`).toBe(true)
}

test('a case with the murder in the study is solvable from the 3D client', async ({ page }) => {
  test.setTimeout(600_000)
  await signInPlaytester(page)
  await newCase(page, 'study')
  await page.goto('/games/mystery?playtest')
  const enter = page.getByRole('button', { name: /Enter the library|Resume/ })
  await enter.waitFor({ timeout: 120_000 })
  await enter.click()
  await page.waitForFunction(() => (window as any).__mm?.debugState().active === true)
  let view = await gameView(page)
  expect(view.murder_room).toBe('study')
  await page.evaluate(() => (window as any).__mm.debugStayHome())
  await expect(page.locator('.objective')).toContainText('lies in the study')
  expect((await state(page)).studyLocked, 'the study was not locked: the master died in it').toBe(false)

  // Through the library to the study door, and in.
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

  type BodyState = { bounds: { minX: number; maxX: number; minZ: number; maxZ: number }; shelfFront: number; focus: number[][] }
  const body = () => page.evaluate(() => (window as any).__mm.debugBody() as BodyState)
  const lying = await body()
  const mid = { x: (lying.bounds.minX + lying.bounds.maxX) / 2, z: (lying.bounds.minZ + lying.bounds.maxZ) / 2 }
  expect(lying.bounds.minX, 'the body lies inside the study').toBeGreaterThan(4.8)
  expect(lying.shelfFront - lying.bounds.maxX, 'clear of the writing desk').toBeGreaterThan(0.08)
  await face(page, mid.x, 0.3, mid.z)
  await page.waitForTimeout(400)
  await shot(page, 'case-body-in-study')

  // Three examinations; the third finds the trace in the cuff.
  await walkTo(page, lying.bounds.minX - 0.4, mid.z, 0.3)
  for (const layer of [1, 2, 3]) {
    await face(page, mid.x, 0.15, mid.z)
    await expect(prompt(page)).toHaveText(/Examine the body/)
    await press(page, 'e')
    await expect(page.locator('.card h3').last()).toBeVisible({ timeout: 45_000 })
    await page.waitForTimeout(700)
    if (layer === 1) await shot(page, 'case-body-examined')
    await page.waitForFunction(() => (window as any).__mm.debugState().active && !(window as any).__mm.examining, null, { timeout: 45_000 })
    await page.waitForTimeout(600)
  }
  view = await gameView(page)
  for (const id of ['body_1', 'body_2', 'body_3']) expect(view.clues.map((c) => c.id)).toContain(id)

  // The weapon was pushed out of sight next door: back through the library to the armchair.
  await walkTo(page, 5.3, -1.5, 0.3)
  await walkTo(page, 4.6, -1.5, 0.25)
  await walkTo(page, 3.6, -1.2, 0.3)
  await walkTo(page, 3.0, -0.8, 0.3)
  await walkTo(page, -1.0, 0.2, 0.35)
  await walkTo(page, -1.6, 0.85, 0.3)
  await face(page, -1.6, 0.5, 2.0)
  try {
    await expect(prompt(page)).toHaveText(/Search the armchair/)
  } catch (error) {
    // Where the detective stands and what the aim passes through, to tell a blocked walk from a missing prompt.
    console.log(JSON.stringify(await page.evaluate(() => {
      const mm = (window as any).__mm
      const ray = mm.scene.activeCamera.getForwardRay(4)
      const hits = mm.scene.multiPickWithRay(ray, (m: any) => m.isPickable && m.isEnabled()) ?? []
      return { player: mm.debugState(), graves: mm.debugCharacter('graves')?.position, ada: mm.debugCharacter('ada')?.position,
        hits: hits.map((h: any) => [h.pickedMesh?.name, Math.round(h.distance * 100) / 100]) }
    })))
    throw error
  }
  await press(page, 'e')
  await page.waitForFunction(() => (window as any).__mm.debugBody().weapon !== null, null, { timeout: 45_000 })
  await page.waitForFunction(() => !(window as any).__mm.examining, null, { timeout: 45_000 })
  view = await gameView(page)
  expect(view.clues.map((c) => c.id), 'the weapon was hidden in the library').toContain('weapon')

  // The case files, the deduction and the accusation.
  await page.waitForTimeout(400)
  await press(page, 'j')
  const journal = page.locator('.journal')
  await expect(journal).toBeVisible()
  await journal.getByRole('button', { name: 'Case files' }).click()
  await page.locator('#files-query').fill('cause of death')
  await journal.getByRole('button', { name: 'Search the files' }).click()
  await expect(journal.locator('.clue h5').first()).toBeVisible({ timeout: 20_000 })
  view = await gameView(page)
  expect(view.clues.map((c) => c.id), "the doctor's note is in the evidence").toContain('coroner')
  const trace = view.clues.find((c) => c.id === 'body_3')!.text
  const killer = whoseTrace(trace, view.suspects)
  const weaponTitle = view.clues.find((c) => c.id === 'weapon')!.title
  const weapon = view.weapons.find((w) => w.name === weaponTitle)!
  console.log(`deduced: ${killer.name} (trace: ${trace}) with the ${weapon.name}, in the study`)
  await journal.getByRole('button', { name: 'Accuse' }).click()
  await journal.locator(`input[name=accused][value=${killer.id}]`).check()
  await journal.locator(`input[name=weapon][value=${weapon.id}]`).check()
  for (const id of ['body_3', 'weapon', 'coroner']) {
    const title = view.clues.find((c) => c.id === id)!.title
    await journal.locator('label.option', { hasText: title }).locator('input[type=checkbox]').check()
  }
  await journal.getByRole('button', { name: 'Make the accusation' }).click()
  await expect(journal.getByRole('alertdialog')).toBeVisible({ timeout: 15_000 })
  await journal.getByRole('button', { name: 'Yes, accuse' }).click()
  await expect(page.locator('#verdict-title')).toHaveText('Case closed', { timeout: 20_000 })
  await shot(page, 'case-verdict', true)
  view = await gameView(page)
  expect(view.status).toBe('solved')
})
