// Phase 5, the main hall (small first version): the house as a place, not two rooms. From the library through its
// west door into the hall; the front door and the stair foot; along the passage north of the rooms to the study's own
// door to the hall, which opens from both sides (in a case where the study is not locked); portal culling across the
// ring of three rooms; and no long frame when moving between them. Pictures go to var/pictures/mystery/hall/.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { enterGame, face, frameStats, press, prompt, savePicture, signInPlaytester, state, visible, walkTo } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/hall/', import.meta.url))
mkdirSync(out, { recursive: true })

async function shot(page: Page, name: string) {
  const stats = await frameStats(page, `${out}${name}.png`)
  expect(visible(stats), `${name}: frame brightness ${JSON.stringify(stats)}`).toBe(true)
  const s = await state(page)
  const budget = await page.evaluate(() => (window as any).__mm.debugBudget().drawn)
  console.log(`${name}: at ${s.x.toFixed(2)}, ${s.z.toFixed(2)} in the ${s.room}, rooms drawn ${s.rooms.join('+')}, ` +
    `${budget.triangles} triangles, ${budget.draws} draws, brightness ${JSON.stringify(stats)}`)
}

const crossing = (page: Page, ms: number) =>
  page.evaluate((ms) => (window as any).__mm.debugFrameTimes(ms) as Promise<{ frames: number; meanMs: number; p95Ms: number; maxMs: number }>, ms)

test('the main hall joins the library and the study, both doors working from both sides', async ({ page }) => {
  test.setTimeout(400_000)
  await signInPlaytester(page)
  // The murder in the study: it is not locked, so its door to the hall can be tried from both sides.
  const created = await page.evaluate(async () => (await fetch('/api/games/mystery/games', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ difficulty: 'easy', murder_room: 'study' }) })).status)
  expect(created, 'a new case').toBe(201)
  await enterGame(page)
  await page.evaluate(() => (window as any).__mm.debugStayHome())

  // Out through the library's west door into the hall.
  await face(page, -4.6, 1.2, 1.2)
  await expect(prompt(page)).toHaveText(/Open the door to the main hall/)
  await press(page, 'e')
  await page.waitForTimeout(1400)
  let timing = crossing(page, 6000)
  await walkTo(page, -5.6, 1.2, 0.25)
  await walkTo(page, -6.6, 1.2, 0.3)
  let frames = await timing
  let s = await state(page)
  console.log(`library into the hall: ${JSON.stringify(frames)}`)
  expect(s.room, 'in the main hall').toBe('hall')
  expect(frames.maxMs, 'no long frame moving into the hall').toBeLessThan(50)
  // The hall's door back to the library works from this side too: closed (aiming at the open leaf, which stands
  // into the hall on its hinge at the doorway's south side) and opened again (aiming at the doorway).
  await face(page, -5.25, 1.2, 0.68)
  await expect(prompt(page)).toHaveText(/Close the door/)
  await press(page, 'e')
  await page.waitForTimeout(1400)
  await face(page, -4.6, 1.2, 1.2)
  await expect(prompt(page)).toHaveText(/Open the door to the library/)
  await press(page, 'e')
  await page.waitForTimeout(1400)
  expect((await state(page)).doorAngle, 'the library door open again from the hall').not.toBe(0)

  // The front door, and the stair foot.
  await face(page, -10.5, 1.5, 1.2)
  await page.waitForTimeout(600)
  await shot(page, 'front-door')
  await walkTo(page, -7.0, 3.0, 0.3)
  await face(page, -8.0, 1.6, 7.8)
  await page.waitForTimeout(600)
  await shot(page, 'stair-foot')

  // Along the passage north of the library, to the study's door into the hall (timed with no picture taken: a
  // picture's read-back and the budget count stall a frame themselves).
  await walkTo(page, -6.6, 5.6, 0.3)
  await walkTo(page, -2.0, 5.6, 0.3)
  await face(page, 6.0, 1.5, 6.0)
  await page.waitForTimeout(500)
  await shot(page, 'passage')
  timing = crossing(page, 9000)
  await walkTo(page, 4.0, 5.6, 0.3)
  await walkTo(page, 8.8, 3.6, 0.3)
  frames = await timing
  console.log(`along the passage: ${JSON.stringify(frames)}`)
  expect(frames.maxMs, 'no long frame along the passage').toBeLessThan(50)
  s = await state(page)
  expect(s.room, 'still in the hall, in the nook north of the study').toBe('hall')
  await face(page, 8.82, 1.2, 2.1)
  await expect(prompt(page)).toHaveText(/Open the study door/)
  await shot(page, 'study-hall-door')
  await press(page, 'e')
  await page.waitForFunction(() => (window as any).__mm.debugState().studyHallDoorOpenness > 0.9, null, { timeout: 5000 })

  // Into the study, and the door from the study's side.
  timing = crossing(page, 6000)
  await walkTo(page, 8.8, 1.0, 0.25)
  await walkTo(page, 8.6, 0.2, 0.25)
  frames = await timing
  s = await state(page)
  console.log(`hall into the study: ${JSON.stringify(frames)}; rooms drawn ${s.rooms.join('+')}`)
  expect(s.room, 'in the study').toBe('study')
  expect(frames.maxMs, 'no long frame moving into the study').toBeLessThan(50)
  // The leaf swings out into the hall's nook: from just inside the doorway, reach through to it.
  const leaf = await page.evaluate(() => {
    const b = (window as any).__mm.library.studyHallDoor.slab.getBoundingInfo().boundingBox
    return { min: b.minimumWorld.asArray(), max: b.maximumWorld.asArray() }
  })
  const leafAt = [(leaf.min[0] + leaf.max[0]) / 2, (leaf.min[2] + leaf.max[2]) / 2]
  console.log(`the open leaf: ${JSON.stringify(leaf)}`)
  // (from a step east of the doorway and at the leaf's upper half, clear of the hunting print beside the door, whose
  // "look behind" box is the nearer target lower down)
  await walkTo(page, 9.05, 1.45, 0.2)
  await face(page, leafAt[0]!, 1.85, leafAt[1]!)
  await expect(prompt(page)).toHaveText(/Close the door/)
  await shot(page, 'study-from-inside')
  await press(page, 'e')
  await page.waitForFunction(() => (window as any).__mm.debugState().studyHallDoorOpenness < 0.01, null, { timeout: 5000 })
  await face(page, 8.82, 1.2, 2.1)
  await expect(prompt(page)).toHaveText(/Open the door to the main hall/)
  s = await state(page)
  expect(s.rooms, 'with both of the study\'s doors shut, only the study is drawn').toEqual(['study'])
  await press(page, 'e')
  await page.waitForFunction(() => (window as any).__mm.debugState().studyHallDoorOpenness > 0.9, null, { timeout: 5000 })
  // Its state is saved with the case: after a reload the door is still open.
  await page.waitForTimeout(800)
  await page.reload()
  const enter = page.getByRole('button', { name: /Enter the library|Resume/ })
  await enter.waitFor({ timeout: 120_000 })
  await enter.click()
  await page.waitForFunction(() => (window as any).__mm?.debugState().active === true)
  expect(await page.evaluate(() => (window as any).__mm.debugState().studyHallDoorOpenness), 'still open after a reload').toBeGreaterThan(0.9)
  // From the library's entrance, looking away from its open hall door (towards the south-east): the hall, behind the
  // library's walls, is not drawn.
  await face(page, 3, 1.4, -3)
  await page.waitForTimeout(400)
  s = await state(page)
  console.log(`from the library, its hall door behind: rooms drawn ${s.rooms.join('+')}`)
  expect(s.rooms, "the hall behind the library's walls is not drawn").toEqual(['library'])
  await savePicture(`${out}library-away-from-hall.png`, await page.locator('canvas.view').screenshot())
})
