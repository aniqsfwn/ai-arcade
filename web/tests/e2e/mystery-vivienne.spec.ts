// Phase 5, third suspect: Vivienne Marchetti, the opera singer, in the main hall (the room the case data puts her in
// most often of those built). Questioned with the same framing and talk panel as the others, what she says becomes a
// card, and the trace she leaves on the body (a single loose pearl) points at her. Review pictures: the three people
// side by side, lit and in black; her face; the conversation; her walk from the side and from behind; the frame times in
// the busiest view with everyone in sight. Pictures go to var/pictures/mystery/vivienne/.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { enterGame, face, frameStats, gameView, press, prompt, savePicture, signInPlaytester, state, visible, walkTo, whoseTrace } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/vivienne/', import.meta.url))
mkdirSync(out, { recursive: true })

async function shot(page: Page, name: string, whole = false) {
  if (whole) await savePicture(`${out}${name}.png`, await page.screenshot())
  const stats = await frameStats(page, whole ? undefined : `${out}${name}.png`)
  expect(visible(stats), `${name}: frame brightness ${JSON.stringify(stats)}`).toBe(true)
}

type Person = { position: number[]; clip: string; groups: string[]; morphTargets: number }
const person = (page: Page, who: string) => page.evaluate((who) => (window as any).__mm.debugCharacter(who) as Person, who)
const bodyOf = (page: Page, who: string) => page.evaluate((who) => (window as any).__mm.debugCharacterBody(who) as { feet: number; head: number }, who)
const framing = (page: Page) => page.evaluate(() => (window as any).__mm.debugFraming() as { crown: number; waist: number; fov: number })
const detail = (page: Page, mode: 'auto' | 'near' | 'light') => page.evaluate((mode) => (window as any).__mm.debugDetail(mode), mode)

async function pictureMode(page: Page, fov: number | null) {
  await page.evaluate((fov) => {
    const mm = (window as any).__mm
    mm.player.camera.fov = fov ?? mm.defaultFov
    let style = document.getElementById('picture-mode')
    if (fov === null) style?.remove()
    else if (!style) {
      style = document.createElement('style')
      style.id = 'picture-mode'
      style.textContent = '.prompt, .card { visibility: hidden !important; }'
      document.head.appendChild(style)
    }
  }, fov)
}

test('Vivienne Marchetti stands in the main hall, is questioned like the others, and her pearl points at her', async ({ page }) => {
  test.setTimeout(600_000)
  await signInPlaytester(page)
  const created = await page.evaluate(async () => (await fetch('/api/games/mystery/games', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ difficulty: 'easy', murder_room: 'library', killer: 'vivienne' }) })).status)
  expect(created, 'a new case in which she did it').toBe(201)
  await enterGame(page)
  await page.evaluate(() => (window as any).__mm.debugStayHome())
  let view = await gameView(page)
  expect(view.suspects.map((s) => s.id), 'all three people the house has are in the case').toEqual(expect.arrayContaining(['graves', 'ada', 'vivienne']))

  // In the main hall, standing, with every clip and her face shapes.
  await page.waitForFunction(() => (window as any).__mm.debugCharacter('vivienne') !== null)
  const v = await person(page, 'vivienne')
  const standing = await bodyOf(page, 'vivienne')
  const roomOf = await page.evaluate(([x, z]) => {
    const mm = (window as any).__mm
    return mm.debugState && x !== undefined ? { x, z } : null
  }, [v.position[0], v.position[2]])
  console.log(`Vivienne at ${v.position.map((n) => n.toFixed(2)).join(', ')} (${JSON.stringify(roomOf)}), clip ${v.clip}, ` +
    `${v.morphTargets} face shapes; head joint ${standing.head.toFixed(3)} m, lowest foot ${standing.feet.toFixed(3)} m`)
  expect(v.groups).toEqual(expect.arrayContaining(['idle', 'listen', 'talk', 'walk', 'turn_left', 'turn_right']))
  expect(v.morphTargets).toBeGreaterThanOrEqual(40)
  expect(v.position[0]!, 'in the hall, west of the library').toBeLessThan(-4.8)
  expect(standing.head, 'taller than the housemaid (1.41 m)').toBeGreaterThan(1.45)
  expect(standing.feet).toBeLessThan(0.12)

  // Into the hall and up to her: the same framing and panel as the others; her answer becomes a card.
  await face(page, -4.6, 1.2, 1.2)
  await expect(prompt(page)).toHaveText(/Open the door to the main hall/)
  await press(page, 'e')
  await page.waitForTimeout(1400)
  await walkTo(page, -5.6, 1.2, 0.25)
  await walkTo(page, -7.0, 3.6, 0.25)
  await page.waitForTimeout(1300)
  let me = await person(page, 'vivienne')
  await face(page, me.position[0]!, 1.45, me.position[2]!)
  await expect(prompt(page)).toHaveText(/Talk to Vivienne Marchetti/)
  const cardsBefore = await page.locator('.card h3').count()
  await press(page, 'e')
  const box = page.getByLabel('Your question')
  await expect(box).toBeFocused()
  await box.fill("Where were you at ten o'clock last night?")
  await box.press('Enter')
  await expect(box).toBeEnabled({ timeout: 30_000 })
  await page.waitForTimeout(900)
  await shot(page, 'conversation', true)
  const f = await framing(page)
  console.log(`her conversation: crown ${f.crown.toFixed(3)}, waist ${f.waist.toFixed(3)}, field of view ${f.fov.toFixed(1)}`)
  expect(Math.abs(f.crown - 0.07), 'her crown near the top of the view').toBeLessThan(0.05)
  expect(f.waist).toBeGreaterThan(0.55)
  expect(f.waist).toBeLessThan(0.8)
  await expect(page.locator('.card h3')).toHaveCount(cardsBefore + 1, { timeout: 15_000 })
  console.log(`her card: "${(await page.locator('.card h3').last().textContent())?.trim()}"`)
  await page.keyboard.press('Escape')
  await expect(page.locator('.talk')).toHaveCount(0)

  // Her face, close.
  await page.waitForTimeout(1500)
  me = await person(page, 'vivienne')
  const head = (await bodyOf(page, 'vivienne')).head
  await face(page, me.position[0]!, head + 0.06, me.position[2]!)
  await pictureMode(page, 0.3)
  await page.waitForTimeout(400)
  await shot(page, 'face')
  await pictureMode(page, null)

  // The three together in the hall's west arm, under its lantern, facing the detective: lit, then in black.
  await walkTo(page, -5.6, 2.2, 0.25)
  await page.evaluate(() => {
    const mm = (window as any).__mm
    mm.debugPlace('graves', -7.9, 1.2, -5.6, 2.2)
    mm.debugPlace('ada', -7.9, 2.1, -5.6, 2.2)
    mm.debugPlace('vivienne', -7.9, 3.0, -5.6, 2.2)
  })
  await detail(page, 'near')
  await page.waitForTimeout(2200)
  await face(page, -7.9, 0.95, 2.1)
  await page.waitForTimeout(300)
  await shot(page, 'three-lit')
  const frames = await page.evaluate(() => (window as any).__mm.debugFrameTimes(3000))
  const budget = await page.evaluate(() => (window as any).__mm.debugBudget())
  console.log(`three in sight, all full: ${budget.drawn.triangles} triangles, ${budget.drawn.draws} draws, memory ${JSON.stringify(budget.memoryMb)}; ` +
    `frames ${JSON.stringify(frames)}; characters ${JSON.stringify(budget.characters)}`)
  await page.evaluate(() => (window as any).__mm.debugSilhouette(true))
  await page.waitForTimeout(300)
  await shot(page, 'three-black')
  await page.evaluate(() => (window as any).__mm.debugSilhouette(false))

  // Her walk across the hall: from the side, and away from the detective.
  await pictureMode(page, 0.75)
  await page.evaluate(() => {
    const mm = (window as any).__mm
    mm.debugPlace('graves', -9.6, -2.3, -5.6, 2.2)
    mm.debugPlace('ada', -9.6, -1.5, -5.6, 2.2)
    mm.debugPlace('vivienne', -8.0, 5.0, -8.0, -2.0)
    mm.debugWalk('vivienne', [[-8.0, -2.0]])
  })
  for (let k = 1; k <= 2; k++) {
    const at = k === 1 ? 2.6 : 2.0
    await page.waitForFunction((at) => (window as any).__mm.debugCharacter('vivienne').position[2] < at, at, { timeout: 10_000 })
    me = await person(page, 'vivienne')
    await face(page, me.position[0]!, 0.85, me.position[2]!)
    await shot(page, `walk-side-${k}`)
  }
  await page.waitForFunction(() => (window as any).__mm.debugCharacter('vivienne').position[2] < -1.8, null, { timeout: 10_000 })
  await page.evaluate(() => {
    const mm = (window as any).__mm
    mm.debugPlace('vivienne', -6.4, 1.4, -6.4, 7.0)
    mm.debugWalk('vivienne', [[-6.4, 6.0]])
  })
  await walkTo(page, -6.4, 0.0, 0.3)
  await page.waitForFunction(() => (window as any).__mm.debugCharacter('vivienne').position[2] > 3.0, null, { timeout: 10_000 })
  me = await person(page, 'vivienne')
  await face(page, me.position[0]!, 0.85, me.position[2]!)
  await shot(page, 'walk-behind')
  await pictureMode(page, null)
  await detail(page, 'auto')
  const copies = await page.evaluate(() => (window as any).__mm.debugCopyMatch('vivienne') as { part: string; gap: number; copyShapes: boolean }[])
  for (const m of copies) {
    expect(m.gap, `her ${m.part} copy follows the part`).toBeLessThan(0.03)
    expect(m.copyShapes).toBe(false)
  }

  // Back to the library and the body: three examinations, the trace a pearl, and it points at her.
  await walkTo(page, -5.6, 1.2, 0.25)
  await walkTo(page, -3.6, 0.6, 0.3)
  await walkTo(page, 1.5, -0.3, 0.35)
  const lying = await page.evaluate(() => (window as any).__mm.debugBody() as { bounds: { minX: number; maxX: number; minZ: number; maxZ: number } })
  const mid = { x: (lying.bounds.minX + lying.bounds.maxX) / 2, z: (lying.bounds.minZ + lying.bounds.maxZ) / 2 }
  await walkTo(page, lying.bounds.minX - 0.35, mid.z, 0.3)
  for (const layer of [1, 2, 3]) {
    await face(page, mid.x, 0.15, mid.z)
    await expect(prompt(page)).toHaveText(/Examine the body/)
    await press(page, 'e')
    await expect(page.locator('.card h3').last()).toBeVisible({ timeout: 45_000 })
    await page.waitForTimeout(700)
    if (layer === 3) await shot(page, 'pearl-trace')
    await page.waitForFunction(() => (window as any).__mm.debugState().active && !(window as any).__mm.examining, null, { timeout: 45_000 })
    await page.waitForTimeout(600)
  }
  view = await gameView(page)
  const trace = view.clues.find((c) => c.id === 'body_3')!.text
  const pointed = whoseTrace(trace, view.suspects)
  console.log(`the trace: "${trace}"; it points at ${pointed.name}`)
  expect(trace).toMatch(/pearl/i)
  expect(pointed.id, 'the trace points at her').toBe('vivienne')
  const s = await state(page)
  console.log(`detective at the end: ${s.x.toFixed(2)}, ${s.z.toFixed(2)} in the ${s.room}`)
})
