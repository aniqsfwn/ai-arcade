// Phase 5, first checkpoint: the study. A case with the murder in the library, so the study is locked behind the key
// on the body. The test tries the locked door (the house says so once in its own voice), takes the key from the body,
// opens the door (the handle turns before the leaf moves, the leaf eases out and settles), walks the study, works the
// desk drawer, searches the desk, picks up the blotting paper, and checks portal culling, the budgets and the frame
// times at each standing point. Then a reload: the door and the drawer come back as they were left.
// Pictures go to var/pictures/mystery/study/.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { enterGame, face, frameStats, newCase, press, prompt, savePicture, signInPlaytester, state, visible, walkTo } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/study/', import.meta.url))
mkdirSync(out, { recursive: true })

async function shot(page: Page, name: string, whole = false) {
  if (whole) await savePicture(`${out}${name}.png`, await page.screenshot())
  const stats = await frameStats(page, whole ? undefined : `${out}${name}.png`)
  expect(visible(stats), `${name}: frame brightness ${JSON.stringify(stats)}`).toBe(true)
}

type Budget = { rooms: Record<string, { meshes: number; triangles: number }>; characters: Record<string, number>;
  drawn: { triangles: number; meshes: number; draws: number; rooms: string[] }; memoryMb: Record<string, number> }

/** The budget numbers and the frame times (capped at 60, then uncapped) where the detective stands now. */
async function measure(page: Page, where: string) {
  await page.waitForTimeout(400)
  const budget = await page.evaluate(() => (window as any).__mm.debugBudget() as Budget)
  const times: Record<string, unknown> = {}
  for (const cap of [60, 0] as const) {
    await page.evaluate((cap) => (window as any).__mm.debugFrameCap(cap), cap)
    await page.waitForTimeout(300)
    times[cap ? 'cap60' : 'uncapped'] = await page.evaluate(() => (window as any).__mm.debugFrameTimes(2000))
  }
  await page.evaluate(() => (window as any).__mm.debugFrameCap(0))
  console.log(`${where}: drawn ${JSON.stringify(budget.drawn)}; frame times ${JSON.stringify(times)}`)
  // The rule on the target PC (this PC since 5 December 2026, PHASE5.md): 60 fps with the 60 cap, the 95th-percentile
  // frame under 20 ms. Triangles, draw calls and memory are reported, no longer limits (they were the Iris Xe's).
  expect((times.cap60 as { p95Ms: number }).p95Ms, `${where}: 95th-percentile frame with the 60 cap`).toBeLessThan(20)
  return budget
}

test('the study: locked until the key is found, then walkable, culled and remembered', async ({ page }) => {
  test.setTimeout(600_000)
  await signInPlaytester(page)
  await newCase(page, 'library')
  await enterGame(page)
  await page.evaluate(() => (window as any).__mm.debugStayHome())
  expect(await page.locator('.objective').textContent(), 'the objective names the body, not the key').not.toMatch(/key|study/i)
  // For the budget table: the library from its entrance with both people in view (the butler at the hearth, the body
  // by the east shelves). Logged, not held to the budget: section 4 of PHASE5.md discusses it.
  await face(page, 2.0, 1.0, 2.2)
  const libraryWorst = await measure(page, 'library from the entrance, the butler and the body in view')

  // The locked door: tried once, the house says why; tried again, one word. The study is not drawn behind it.
  await walkTo(page, 3.4, -1.5)
  await face(page, 4.5, 1.2, -1.5)
  await expect(prompt(page)).toHaveText(/Try the study door/)
  await press(page, 'e')
  await expect(page.locator('.messages li.locked').last()).toContainText("master's private room")
  await page.waitForTimeout(600)
  await press(page, 'e')
  await expect(page.locator('.messages li.locked').last()).toHaveText(/^Locked\.$/)
  const shut = await state(page)
  expect(shut.studyLocked).toBe(true)
  expect(shut.rooms, 'behind a shut door the study is not drawn').not.toContain('study')
  expect(shut.studyDoorOpenness).toBe(0)

  // The key is on the body: examine it twice (the second look finds the watch and the keys).
  type BodyState = { bounds: { minX: number; maxX: number; minZ: number; maxZ: number } }
  const lying = await page.evaluate(() => (window as any).__mm.debugBody() as BodyState)
  const mid = { x: (lying.bounds.minX + lying.bounds.maxX) / 2, z: (lying.bounds.minZ + lying.bounds.maxZ) / 2 }
  await walkTo(page, 1.5, -0.3, 0.35)
  await walkTo(page, lying.bounds.minX - 0.35, mid.z, 0.3)
  for (let layer = 1; layer <= 2; layer++) {
    await face(page, mid.x, 0.15, mid.z)
    await expect(prompt(page)).toHaveText(/Examine the body/)
    await press(page, 'e')
    await expect(page.locator('.card h3').last()).toBeVisible({ timeout: 45_000 })
    await page.waitForFunction(() => (window as any).__mm.debugState().active && !(window as any).__mm.examining, null, { timeout: 45_000 })
    await page.waitForTimeout(600)
  }
  expect((await state(page)).studyLocked, 'the study key was on the ring').toBe(false)

  // Opening it: sample the leaf every frame from the key press. The handle turns first, the leaf starts slowly,
  // swings about a degree or two past open and settles.
  // Round the south end of the body and the reading desk's east end (the desk stands at z -1.85 to -1.26).
  await walkTo(page, 2.4, -0.75, 0.3)
  await walkTo(page, 3.3, -0.85, 0.3)
  await walkTo(page, 3.5, -1.5, 0.25)
  await face(page, 4.5, 1.2, -1.5)
  await expect(prompt(page)).toHaveText(/Open the study door/)
  await page.evaluate(() => {
    const w = window as any
    w.__door = []
    w.__pressedAt = null
    window.addEventListener('keydown', () => { w.__pressedAt ??= performance.now() }, { once: true })
    const t0 = performance.now()
    const sample = () => {
      w.__door.push([performance.now(), w.__mm.debugState().studyDoorOpenness])
      if (performance.now() - t0 < 4000) requestAnimationFrame(sample)
    }
    requestAnimationFrame(sample)
  })
  await press(page, 'e')
  await page.waitForFunction(() => (window as any).__mm.debugState().studyDoorOpenness > 0.45, null, { timeout: 5000 })
  await shot(page, 'door-half-open')
  await expect(page.locator('.messages li').last()).toContainText('The study key from the ring turns')
  await page.waitForTimeout(2600)
  const swing = await page.evaluate(() => {
    const w = window as any
    const at = w.__pressedAt as number
    const samples = (w.__door as [number, number][]).filter(([t]) => t >= at).map(([t, x]) => [t - at, x] as [number, number])
    const when = (share: number) => samples.find(([, x]) => x >= share)?.[0] ?? -1
    const peak = Math.max(...samples.map(([, x]) => x))
    return { first: when(0.01), tenth: when(0.1), half: when(0.5), most: when(0.95), peakDeg: (peak - 1) * 100.3, end: samples[samples.length - 1]![1] }
  })
  console.log(`study door swing (ms from the key press): ${JSON.stringify(swing)}`)
  expect(swing.first, 'the handle turns before the leaf moves').toBeGreaterThan(100)
  expect(swing.tenth, 'the heavy leaf starts slowly').toBeGreaterThan(250)
  expect(swing.most).toBeGreaterThan(700)
  expect(swing.most).toBeLessThan(1300)
  expect(swing.peakDeg, 'a degree or two past open').toBeGreaterThan(0.5)
  expect(swing.peakDeg).toBeLessThan(3)
  expect(Math.abs(swing.end - 1)).toBeLessThan(0.01)
  expect((await state(page)).world['door_library__study']).toBe('open')

  // The study seen from the library through the open door (from north of the reading desk).
  await walkTo(page, 3.2, -0.8, 0.3)
  await walkTo(page, 1.5, -1.0, 0.3)
  await face(page, 9.15, 1.0, -1.35)
  await page.waitForTimeout(400)
  expect((await state(page)).rooms, 'through the open door the study is drawn').toContain('study')
  await shot(page, 'study-from-library')
  const fromLibrary = await measure(page, 'library, looking into the study')

  // Turned away from the door, the study is not drawn even though the door is open.
  await face(page, -4, 1.4, 2)
  await page.waitForTimeout(300)
  expect((await state(page)).rooms, 'looking away from the open door').not.toContain('study')
  const libraryOnly = await measure(page, 'library, looking away from the study')

  // In: the doorway, and two other standing points. The frames while walking from the library into the study are
  // timed: moving between rooms must bring no long frame (a hitch the eye sees, taken here as over 50 ms).
  const crossing = page.evaluate(() => (window as any).__mm.debugFrameTimes(7000) as Promise<{ frames: number; meanMs: number; p95Ms: number; maxMs: number }>)
  await walkTo(page, 3.4, -1.0, 0.3)
  await walkTo(page, 4.0, -1.5, 0.25)
  await walkTo(page, 4.6, -1.5, 0.25)
  await walkTo(page, 5.3, -1.5, 0.25)
  const crossed = await crossing
  const cap = await page.evaluate(() => (window as any).__mm.settings.frameCap)
  console.log(`walking from the library into the study (frame cap ${cap || 'none'}): ${JSON.stringify(crossed)}`)
  expect(crossed.maxMs, 'no long frame moving between rooms').toBeLessThan(50)
  await face(page, 9.15, 1.0, -1.35)
  await page.waitForTimeout(500)
  const inside = await state(page)
  expect(inside.room).toBe('study')
  expect(inside.x, 'standing inside the study').toBeGreaterThan(4.9)
  await shot(page, 'study-from-doorway')
  const doorway = await measure(page, 'study doorway, looking at the desk')

  await walkTo(page, 7.2, -2.9, 0.3)
  await walkTo(page, 9.6, -3.0, 0.3)
  await face(page, 6.4, 1.2, 1.4)
  await shot(page, 'study-from-window')
  await measure(page, 'study by the window, looking at the north wall')

  await walkTo(page, 7.4, 0.2, 0.3)
  await walkTo(page, 10.5, -0.35, 0.3)
  await face(page, 5.0, 1.3, -1.6)
  await shot(page, 'study-from-desk')
  await measure(page, 'study behind the desk, looking at the door')

  // The library seen from the study through the open door (round the north side of the writing desk).
  await walkTo(page, 10.4, 0.0, 0.3)
  await walkTo(page, 8.2, 0.0, 0.3)
  await walkTo(page, 7.6, -1.5, 0.3)
  await face(page, -1, 1.4, -1.5)
  await page.waitForTimeout(400)
  expect((await state(page)).rooms, 'the library is drawn through the open door').toContain('library')
  await shot(page, 'library-from-study')
  await measure(page, 'study, looking into the library')

  // The desk: open the drawer (it sticks, slides, knocks at its stop), search the desk, read the blotting paper.
  await walkTo(page, 8.2, 0.0, 0.3)
  await walkTo(page, 10.4, 0.0, 0.3)
  await walkTo(page, 10.35, -1.35, 0.2)
  await face(page, 9.56, 0.67, -1.35)
  await expect(prompt(page)).toHaveText(/Open the desk drawer/)
  await press(page, 'e')
  await page.waitForTimeout(1000)
  const drawer = await state(page)
  expect(drawer.studyDrawer).toBeGreaterThan(0.98)
  expect(drawer.world['writing_desk']).toBe('open')
  await face(page, 9.7, 0.6, -1.35)
  await shot(page, 'desk-drawer-open')

  const clockBefore = await page.locator('.clock').textContent()
  await face(page, 8.95, 0.79, -1.0)
  await expect(prompt(page)).toHaveText(/Search the writing desk/)
  await press(page, 'e')
  await expect(page.locator('.messages li, .cards li.card').first()).toBeVisible({ timeout: 30_000 })
  await expect(page.locator('.clock')).not.toHaveText(clockBefore ?? '')

  await face(page, 9.29, 0.795, -1.77)
  await expect(prompt(page)).toHaveText(/Pick up: blotting paper/)
  await press(page, 'e')
  await expect(page.locator('.inspect h3')).toHaveText('Blotting paper')
  await page.waitForTimeout(500)
  await shot(page, 'blotting-paper-inspected', true)
  await press(page, 'e')
  await page.waitForFunction(() => (window as any).__mm.debugState().inspecting === false, null, { timeout: 5000 })

  // Close the door from inside: only the study is drawn, and fewer draw calls than with the library behind it.
  await walkTo(page, 10.4, 0.0, 0.3)
  await walkTo(page, 8.2, 0.0, 0.3)
  await walkTo(page, 6.4, -1.5, 0.3)
  await face(page, 5.2, 1.2, -0.85) // the open leaf stands into the study along its north jamb
  await expect(prompt(page)).toHaveText(/Close the door/)
  await press(page, 'e')
  await page.waitForFunction(() => (window as any).__mm.debugState().studyDoorOpenness === 0, null, { timeout: 5000 })
  await face(page, 4.6, 1.2, -1.5)
  await page.waitForTimeout(300)
  expect((await state(page)).rooms).toEqual(['study'])
  const studyOnly = await measure(page, 'study, door shut, looking at it')
  await page.evaluate(() => (window as any).__mm.debugCulling(false))
  await page.waitForTimeout(300)
  const everything = await measure(page, 'study, door shut, culling off (every room drawn)')
  await page.evaluate(() => (window as any).__mm.debugCulling(true))
  expect(studyOnly.drawn.draws, 'culling the library and the hall saves draw calls').toBeLessThan(everything.drawn.draws)
  console.log(`budget: ${JSON.stringify({ rooms: doorway.rooms, characters: doorway.characters, memoryMb: doorway.memoryMb })}`)
  console.log(`library worst view: ${JSON.stringify(libraryWorst.drawn)}`)
  console.log(`draw calls: library looking into the study ${fromLibrary.drawn.draws}, library alone ${libraryOnly.drawn.draws}, ` +
    `study doorway ${doorway.drawn.draws}, study alone ${studyOnly.drawn.draws}, everything ${everything.drawn.draws}`)

  // Open it again and reload: the door and the drawer come back as they were left.
  await expect(prompt(page)).toHaveText(/Open the door to the library/)
  await press(page, 'e')
  await page.waitForTimeout(1800)
  expect((await state(page)).world['door_library__study']).toBe('open')
  await page.waitForTimeout(600) // the save is batched
  await page.reload()
  await enterGame(page)
  const restored = await state(page)
  expect(restored.world).toMatchObject({ door_library__study: 'open', writing_desk: 'open' })
  expect(restored.studyDoorOpenness).toBe(1)
  expect(restored.studyDrawer).toBe(1)
})
