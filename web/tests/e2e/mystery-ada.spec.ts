// Phase 5, second checkpoint: Ada Finn, the housemaid, in the game. She stands in the library (the room the case
// data puts her in most often that is built), she can be questioned with the same framing and talk panel as the butler,
// what she says becomes a card, and the trace she leaves on the body (lace from a maid's cap) points at her. Also the
// review pictures (beside the butler lit and in black, her face, both conversations, her walk from the side and from
// behind), the library's budget with all three people in sight, and whether the first switch to a person's lighter
// copy compiles a shader in the middle of play. Pictures go to var/pictures/mystery/ada/.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { enterGame, face, frameStats, gameView, press, prompt, savePicture, signInPlaytester, state, visible, walkTo, whoseTrace } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/ada/', import.meta.url))
mkdirSync(out, { recursive: true })

async function shot(page: Page, name: string, whole = false) {
  if (whole) await savePicture(`${out}${name}.png`, await page.screenshot())
  const stats = await frameStats(page, whole ? undefined : `${out}${name}.png`)
  expect(visible(stats), `${name}: frame brightness ${JSON.stringify(stats)}`).toBe(true)
}

type Person = { position: number[]; clip: string; groups: string[]; morphTargets: number; speaking: boolean; look: number }
type Match = { part: string; triangles: [number, number]; gap: number; copyShapes: boolean; sameSkeleton: boolean }
type Budget = { drawn: { triangles: number; meshes: number; draws: number; rooms: string[]; engineTriangles: number };
  characters: Record<string, number>; memoryMb: { textures: number; geometry: number; screen: number; total: number } }
const person = (page: Page, who: 'graves' | 'ada') => page.evaluate((who) => (window as any).__mm.debugCharacter(who) as Person, who)
const bodyOf = (page: Page, who: 'graves' | 'ada') => page.evaluate((who) => (window as any).__mm.debugCharacterBody(who) as { feet: number; head: number }, who)
const shaders = (page: Page) => page.evaluate(() => (window as any).__mm.debugShaders() as { compiled: number })
const budget = (page: Page) => page.evaluate(() => (window as any).__mm.debugBudget() as Budget)
const detail = (page: Page, mode: 'auto' | 'near' | 'light') => page.evaluate((mode) => (window as any).__mm.debugDetail(mode), mode)
const framing = (page: Page) => page.evaluate(() => (window as any).__mm.debugFraming() as { crown: number; waist: number; fov: number; light: number })

/** Which of the three people have a part drawn in this frame (their full part or its lighter copy). */
const inSight = (page: Page) => page.evaluate(() => {
  const mm = (window as any).__mm
  const active = mm.scene.getActiveMeshes()
  const drawn = new Set<unknown>()
  for (let i = 0; i < active.length; i++) drawn.add(active.data[i])
  const any = (meshes: unknown[]) => meshes.some((m) => drawn.has(m))
  return { graves: any(mm.graves.meshes), ada: any(mm.ada.meshes), body: any(mm.victim.allMeshes) }
})

/** For pictures of her alone: the aiming prompt and the evidence cards hidden, and the view narrowed (radians). */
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

/** Opens a conversation with the person in front, asks one question and waits for the whole answer. */
async function question(page: Page, name: RegExp, words: string) {
  await expect(prompt(page)).toHaveText(name)
  await press(page, 'e')
  const box = page.getByLabel('Your question')
  await expect(box).toBeFocused()
  await box.fill(words)
  await box.press('Enter')
  await expect(box).toBeEnabled({ timeout: 30_000 })
  await page.waitForTimeout(900) // the framing has settled and the reply has been drawn
  const said = (await page.locator('.talk .said').textContent())?.trim() ?? ''
  expect(said.length, 'a reply').toBeGreaterThan(10)
  return said
}

test('Ada Finn stands in the library, is questioned like the butler, and her lace points at her', async ({ page }) => {
  test.setTimeout(600_000)
  await signInPlaytester(page)
  // A fresh case in the library in which she is the one who did it, so her trace is on the body (the service honours
  // the killer only with the practice model, which every test runs on).
  const created = await page.evaluate(async () => (await fetch('/api/games/mystery/games', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ difficulty: 'easy', murder_room: 'library', killer: 'ada' }) })).status)
  expect(created, 'a new case').toBe(201)
  await enterGame(page)
  await page.evaluate(() => (window as any).__mm.debugStayHome())
  let view = await gameView(page)
  expect(view.suspects.map((s) => s.id), 'both people the house has are in the case').toEqual(expect.arrayContaining(['graves', 'ada']))

  // She is in the library, standing (hands clasped at the apron), with every clip and her face shapes.
  await page.waitForFunction(() => (window as any).__mm.debugCharacter('ada') !== null)
  const ada = await person(page, 'ada')
  console.log(`Ada at ${ada.position.map((v) => v.toFixed(2)).join(', ')}, clip ${ada.clip}, ${ada.morphTargets} face shapes`)
  expect(ada.groups).toEqual(expect.arrayContaining(['idle', 'listen', 'talk', 'walk', 'turn_left', 'turn_right']))
  expect(ada.morphTargets).toBeGreaterThanOrEqual(40)
  expect(Math.abs(ada.position[0]!), 'inside the library (x)').toBeLessThan(4.4)
  expect(Math.abs(ada.position[2]!), 'inside the library (z)').toBeLessThan(3.9)
  const standing = await bodyOf(page, 'ada')
  console.log(`Ada standing: head joint ${standing.head.toFixed(3)} m, lowest foot ${standing.feet.toFixed(3)} m`)
  expect(standing.head, 'a smaller woman: her head joint well below the butler\'s (about 1.55 m)').toBeLessThan(1.5)
  expect(standing.head).toBeGreaterThan(1.3)
  expect(standing.feet, 'feet on the boards').toBeLessThan(0.12)
  const startShaders = (await shaders(page)).compiled
  console.log(`shaders compiled while the house loaded: ${startShaders}`)

  // Questioning her: the same framing and panel as the butler; what she says becomes a card.
  await walkTo(page, -3.4, -0.9, 0.2)
  await page.waitForTimeout(1200) // she notices, turns and listens
  let a = await person(page, 'ada')
  await face(page, a.position[0]!, 1.35, a.position[2]!)
  const cardsBefore = await page.locator('.card h3').count()
  const herReply = await question(page, /Talk to Ada Finn/, "Where were you at ten o'clock last night?")
  await shot(page, 'ada-conversation', true)
  const herFrame = await framing(page)
  a = await person(page, 'ada')
  console.log(`Ada's conversation: crown ${herFrame.crown.toFixed(3)}, waist ${herFrame.waist.toFixed(3)}, field of view ` +
    `${herFrame.fov.toFixed(1)}, key light ${herFrame.light.toFixed(2)}, clip ${a.clip}; she said "${herReply.slice(0, 90)}"`)
  expect(Math.abs(herFrame.crown - 0.07), 'her crown near the top of the view').toBeLessThan(0.05)
  expect(herFrame.waist, 'her waist at the top of the talk panel').toBeGreaterThan(0.55)
  expect(herFrame.waist).toBeLessThan(0.8)
  await expect(page.locator('.card h3')).toHaveCount(cardsBefore + 1, { timeout: 15_000 })
  const card = (await page.locator('.card h3').last().textContent())?.trim()
  view = await gameView(page)
  console.log(`her card: "${card}"; clues now ${view.clues.map((c) => c.id).join(', ')}`)
  await page.keyboard.press('Escape')
  await expect(page.locator('.talk')).toHaveCount(0)

  // Her face, close: from where the detective stands, the view narrowed on her head (she is lit by the room alone).
  await page.waitForTimeout(1500)
  a = await person(page, 'ada')
  const head = (await bodyOf(page, 'ada')).head
  await face(page, a.position[0]!, head + 0.06, a.position[2]!)
  await pictureMode(page, 0.3)
  await page.waitForTimeout(400)
  await shot(page, 'ada-face')
  await pictureMode(page, null)

  // To the butler at the hearth and the same conversation with him. On the way she drops to her lighter copy for the
  // first time: count the shaders and watch the frame intervals while that happens.
  const timing = page.evaluate(() => (window as any).__mm.debugFrameTimes(9000) as Promise<{ frames: number; meanMs: number; p95Ms: number; maxMs: number }>)
  await walkTo(page, -2.8, 1.0, 0.35)
  await walkTo(page, -2.9, 2.9, 0.35)
  const switched = await page.evaluate(() => (window as any).__mm.debugDetailState())
  const walkFrames = await timing
  const afterWalk = (await shaders(page)).compiled
  console.log(`walking away from her: she is drawn ${switched.ada.light ? 'light' : 'full'} at ${switched.ada.distance.toFixed(2)} m; ` +
    `shaders compiled on the way ${afterWalk - startShaders}; frames ${JSON.stringify(walkFrames)}`)
  expect(switched.ada.light, 'she is drawn light from the hearth').toBe(true)
  expect(afterWalk - startShaders, 'no shader compiled by the first switch to her lighter copy').toBe(0)
  await page.waitForTimeout(1500)
  const g = await person(page, 'graves')
  await face(page, g.position[0]!, 1.5, g.position[2]!)
  await question(page, /Talk to Arthur Graves/, "Where were you at ten o'clock last night?")
  await shot(page, 'graves-conversation', true)
  const hisFrame = await framing(page)
  console.log(`Graves's conversation: crown ${hisFrame.crown.toFixed(3)}, waist ${hisFrame.waist.toFixed(3)}, field of view ${hisFrame.fov.toFixed(1)}`)
  expect(Math.abs(hisFrame.crown - 0.07)).toBeLessThan(0.05)
  await page.keyboard.press('Escape')
  await expect(page.locator('.talk')).toHaveCount(0)

  // The body, three examinations to the trace in the cuff: lace, and the journal's descriptions point at her.
  await walkTo(page, -2.8, 1.0, 0.35)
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
    if (layer === 3) await shot(page, 'lace-trace')
    await page.waitForFunction(() => (window as any).__mm.debugState().active && !(window as any).__mm.examining, null, { timeout: 45_000 })
    await page.waitForTimeout(600)
  }
  view = await gameView(page)
  const trace = view.clues.find((c) => c.id === 'body_3')!.text
  const pointed = whoseTrace(trace, view.suspects)
  console.log(`the trace: "${trace}"; it points at ${pointed.name}`)
  expect(trace, 'the trace is lace').toMatch(/lace/i)
  expect(pointed.id, 'the trace points at her').toBe('ada')
  expect(await page.evaluate(() => (window as any).__mm.debugBody().trace), 'the lace lies on the cuff').toBe(true)

  // The library's worst view: from the south-east corner with all three people in sight. As the game draws it (by
  // distance), all forced full, and all forced light; the shader count must not move through the forced switches.
  await walkTo(page, 2.9, -3.0, 0.3)
  await face(page, 2.9 - 0.61 * 5, 1.1, -3.0 + 0.79 * 5)
  await page.waitForTimeout(800)
  const sight = await inSight(page)
  console.log(`in sight from the corner: ${JSON.stringify(sight)}`)
  expect(sight, 'all three people in sight').toEqual({ graves: true, ada: true, body: true })
  const byDistance = await budget(page)
  console.log(`people from the corner: ${JSON.stringify(await page.evaluate(() => (window as any).__mm.debugDetailState()))}`)
  const beforeSwitches = (await shaders(page)).compiled
  await detail(page, 'near')
  await page.waitForTimeout(600)
  const full = await budget(page)
  await detail(page, 'light')
  await page.waitForTimeout(600)
  const light = await budget(page)
  await detail(page, 'auto')
  const afterSwitches = (await shaders(page)).compiled
  for (const [name, b] of [['by distance', byDistance], ['all full', full], ['all light', light]] as const) {
    console.log(`budget, all people in sight, ${name}: ${b.drawn.triangles} triangles (engine ${b.drawn.engineTriangles}), ` +
      `${b.drawn.draws} draw calls, ${b.drawn.meshes} meshes, rooms ${b.drawn.rooms.join('+')}; memory ${JSON.stringify(b.memoryMb)} MB`)
  }
  console.log(`characters (full triangles): ${JSON.stringify(full.characters)}`)
  expect(afterSwitches - beforeSwitches, 'no shader compiled switching everyone full and light').toBe(0)

  // The worst view with all three in sight, searched: every half metre of the library's floor where the detective can
  // stand (clear of the furniture's colliders and the people), twelve directions at each.
  // Each person is drawn as they could be there at worst: full anywhere short of their switch to the lighter copy
  // (coming from close by, the band keeps them full until then).
  const search = await page.evaluate(async () => {
    const mm = (window as any).__mm
    const frame = () => new Promise((resolve) => requestAnimationFrame(() => resolve(null)))
    const people = [[mm.gravesDetail, mm.graves.position, mm.graves.meshes], [mm.adaDetail, mm.ada.position, mm.ada.meshes],
      [mm.victimDetail, mm.victim.root.position, mm.victim.allMeshes]]
    const body = mm.player.body
    const saved = body.position.clone()
    const blocked = [...mm.library.colliders, ...mm.scene.meshes.filter((m: any) => /block/i.test(m.name))]
      .map((m: any) => m.getBoundingInfo().boundingBox)
      // (merged room meshes that span the floor are not obstacles; walls are thin in one direction)
      .filter((b: any) => b.maximumWorld.y > 0.3 && b.minimumWorld.y < 1.2 &&
        Math.min(b.maximumWorld.x - b.minimumWorld.x, b.maximumWorld.z - b.minimumWorld.z) < 3)
    const standable = (x: number, z: number) => !blocked.some((b: any) => x > b.minimumWorld.x - 0.3 && x < b.maximumWorld.x + 0.3 &&
      z > b.minimumWorld.z - 0.3 && z < b.maximumWorld.z + 0.3) &&
      people.slice(0, 2).every(([, at]) => Math.hypot(x - at.x, z - at.z) > 0.6)
    let worst: any = null
    let views = 0
    let points = 0
    for (let x = -4.0; x <= 4.01; x += 0.5) {
      for (let z = -3.5; z <= 3.51; z += 0.5) {
        if (!standable(x, z)) continue
        points++
        body.position.set(x, saved.y, z)
        for (const [detail, at] of people) detail.mode = Math.hypot(x - at.x, z - at.z) < detail.lightBeyond ? 'near' : 'light'
        for (let k = 0; k < 12; k++) {
          mm.player.face((k * Math.PI) / 6, 0.12)
          await frame()
          await frame()
          const active = new Set<unknown>()
          const list = mm.scene.getActiveMeshes()
          for (let i = 0; i < list.length; i++) active.add(list.data[i])
          if (!people.every(([, , meshes]) => meshes.some((m: unknown) => active.has(m)))) continue
          views++
          const b = mm.debugBudget()
          if (!worst || b.drawn.triangles > worst.triangles) {
            worst = { x, z, yaw: k * 30, triangles: b.drawn.triangles, engine: b.drawn.engineTriangles, draws: b.drawn.draws,
              rooms: b.drawn.rooms, full: people.map(([detail]) => detail.mode === 'near') }
          }
        }
      }
    }
    body.position.copyFrom(saved)
    for (const [detail] of people) detail.mode = 'auto'
    return { worst, views, points }
  })
  console.log(`worst view with all three in sight (${search.views} such views from ${search.points} standing points): ${JSON.stringify(search.worst)}`)
  // The picture of that view, drawn as the search counted it.
  await page.evaluate(async (w) => {
    const mm = (window as any).__mm
    const saved = mm.player.body.position.clone()
    const people = [[mm.gravesDetail, 0], [mm.adaDetail, 1], [mm.victimDetail, 2]] as const
    for (const [detail, i] of people) detail.mode = w.full[i] ? 'near' : 'light'
    mm.player.body.position.set(w.x, saved.y, w.z)
    mm.player.face((w.yaw * Math.PI) / 180, 0.12)
    ;(window as any).__savedSpot = [saved.x, saved.y, saved.z]
  }, search.worst)
  await page.waitForTimeout(500)
  await shot(page, 'worst-view')
  // Frame times in that view on the target PC (this one): uncapped (the screen's 165 Hz is the ceiling) and with the 60
  // cap, at the test's window size and at the screen's full 2560 by 1440, with the render scale the game chose.
  const frameTimes = () => page.evaluate(async () => {
    const mm = (window as any).__mm
    const cap = mm.settings.frameCap
    mm.debugFrameCap(0)
    await new Promise((resolve) => setTimeout(resolve, 500))
    const uncapped = await mm.debugFrameTimes(3000)
    mm.debugFrameCap(60)
    await new Promise((resolve) => setTimeout(resolve, 500))
    const cap60 = await mm.debugFrameTimes(3000)
    mm.debugFrameCap(cap)
    return { size: [mm.engine.getRenderWidth(), mm.engine.getRenderHeight()], scale: mm.scale, uncapped, cap60 }
  })
  const testSize = await frameTimes()
  await page.setViewportSize({ width: 2560, height: 1440 })
  await page.waitForTimeout(1500)
  const fullSize = await frameTimes()
  await page.setViewportSize({ width: 1400, height: 860 })
  await page.waitForTimeout(800)
  console.log(`worst view frame times, test window: ${JSON.stringify(testSize)}`)
  console.log(`worst view frame times, 2560 by 1440: ${JSON.stringify(fullSize)}`)
  expect(fullSize.cap60.p95Ms, "the worst view at the screen's size: 95th-percentile frame under 20 ms with the 60 cap").toBeLessThan(20)
  await page.evaluate(() => {
    const mm = (window as any).__mm
    const [x, y, z] = (window as any).__savedSpot
    mm.player.body.position.set(x, y, z)
    mm.debugDetail('auto')
  })
  // Over the 150k visible-set budget (reported for a decision: one room of about 90k drawn plus two people near enough
  // to be drawn full does not fit). This bound only keeps it from growing unnoticed.
  expect(search.worst.triangles, 'the worst view with all three in sight, as reported').toBeLessThan(200_000)
  // Draw calls and GPU memory are reported, not limits: the Iris Xe budgets ended with the change of target
  // machine on 5 December 2026. The rule now is the frame times measured above.

  // Side by side in the middle of the room, both facing the detective: lit, then in black (the silhouette test).
  await walkTo(page, 0.4, -0.4, 0.25)
  await page.evaluate(() => {
    const mm = (window as any).__mm
    mm.debugPlace('graves', -2.3, 0.0, 0.4, -0.4)
    mm.debugPlace('ada', -2.3, -0.8, 0.4, -0.4)
  })
  await detail(page, 'near')
  await page.waitForTimeout(2200) // both turn to face this way
  await face(page, -2.3, 0.95, -0.4)
  await page.waitForTimeout(300)
  await shot(page, 'beside-graves-lit')
  await page.evaluate(() => (window as any).__mm.debugSilhouette(true))
  await page.waitForTimeout(300)
  await shot(page, 'beside-graves-black')
  await page.evaluate(() => (window as any).__mm.debugSilhouette(false))

  // Her walk from the side: along the butler's own path past the detective, four moments of the stride.
  await page.evaluate(() => {
    const mm = (window as any).__mm
    mm.debugPlace('graves', -1.55, 3.05, -1.6, -1)
    mm.debugPlace('ada', -2.6, 1.8, -2.3, -1.6)
    mm.debugWalk('ada', [[-2.3, -1.6]])
  })
  // Square to the detective's view (she crosses z = -0.4 in front of him): two moments half a stride cycle apart.
  await pictureMode(page, 0.75)
  for (let k = 1; k <= 2; k++) {
    const at = k === 1 ? -0.1 : -0.7
    await page.waitForFunction((at) => (window as any).__mm.debugCharacter('ada').position[2] < at, at, { timeout: 10_000 })
    a = await person(page, 'ada')
    await face(page, a.position[0]!, 0.8, a.position[2]!)
    await shot(page, `walk-side-${k}`)
    const copies = await page.evaluate(() => (window as any).__mm.debugCopyMatch('ada') as Match[])
    for (const m of copies) {
      expect(m.gap, `walking: her ${m.part} copy follows the part (metres)`).toBeLessThan(0.03)
      expect(m.copyShapes).toBe(false)
      expect(m.sameSkeleton).toBe(true)
    }
    if (k === 1) console.log(`her copies: ${copies.map((m) => `${m.part} ${m.triangles[0]}->${m.triangles[1]} gap ${(m.gap * 100).toFixed(1)} cm`).join('; ')}`)
  }

  // From behind: she walks away from the detective along the clear middle of the room.
  await page.waitForFunction(() => (window as any).__mm.debugCharacter('ada').position[2] < -1.5, null, { timeout: 10_000 })
  await page.evaluate(() => {
    const mm = (window as any).__mm
    mm.debugPlace('ada', -0.4, -0.45, -3.3, -0.45)
    mm.debugWalk('ada', [[-3.3, -0.45]])
  })
  for (let k = 1; k <= 2; k++) {
    const at = k === 1 ? -1.5 : -2.1
    await page.waitForFunction((at) => (window as any).__mm.debugCharacter('ada').position[0] < at, at, { timeout: 10_000 })
    a = await person(page, 'ada')
    await face(page, a.position[0]!, 0.8, a.position[2]!)
    await shot(page, `walk-behind-${k}`)
  }
  await pictureMode(page, null)
  await detail(page, 'auto')
  const me = await state(page)
  console.log(`detective for the walk pictures at ${me.x.toFixed(2)}, ${me.z.toFixed(2)}`)
})
