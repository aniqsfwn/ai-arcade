// Phase 3 playtest: Arthur Graves, the first complete character, reviewed at 60 and then 30 FPS caps.
// It checks what a player would notice: he stands on the floor, looks at the detective, walks at the speed his
// feet move, turns to listen when approached, and mouths his reply while it streams in. Screenshots of each
// state go to var/pictures/mystery/playtest/ for the visual review.
import { expect, test, type Page } from '@playwright/test'
import { enterGame, face, frameStats, newCase, press, prompt, savePicture, shots, signInPlaytester, state, walkTo } from './helpers'

type Butler = { position: number[]; yaw: number; clip: string; weights: Record<string, number>;
  face: Record<string, number>; look: number; speaking: boolean; morphTargets: number; groups: string[] }

const butler = (page: Page) => page.evaluate(() => (window as any).__mm.debugCharacter() as Butler)
/** Ball-of-foot and head joint heights (metres) and how far his gaze is off the detective's eyes (degrees). */
const body = (page: Page) => page.evaluate(() =>
  (window as any).__mm.debugCharacterBody() as { feet: number; head: number; gaze: number | null })
/**
 * Best eye contact over four seconds: he glances away now and then on purpose (every 1.8 to 3.5 s when the case makes
 * him nervous, for up to 1.3 s and a moment to come back), so a shorter window can fall on a glance.
 */
async function eyeContact(page: Page) {
  let best = 180
  for (let i = 0; i < 20; i++) {
    best = Math.min(best, (await body(page)).gaze ?? 180)
    await page.waitForTimeout(200)
  }
  return best
}
/** On the floor the lower ball-of-foot joint sits at about 0.01 m. */
const planted = (feet: number) => feet > -0.025 && feet < 0.05
/**
 * Walking: at heel strike the planted foot stands on its heel with the ball of the foot raised up to about 5 cm, so a
 * moment of the stride is allowed a little more (the same limit as the walk in the character lab, phase3-visual).
 */
const walkingFoot = (feet: number) => feet > -0.03 && feet < 0.06

/**
 * How smoothly his head moves, sampled on every rendered frame for `ms`: the largest single-frame move (mm) and the
 * fastest single frame (mm/s, so the limit means the same at 30, 60 and 165 frames a second), and how often its
 * velocity reverses (per second, for the same reason). Only frames where one standing clip (idle or listen) fully carries the pose count, so a
 * bend to the fire is not mistaken for a tremor. Capture tremor showed as a zig-zag at the key rate: 5 to 6 mm in a
 * 6 ms frame (about 1000 mm/s) and about 13 reversals a second (half of the 30 keys); standing still now peaks near
 * 110 mm/s with one or two reversals a second (breathing, small corrections of his look).
 */
async function headSmoothness(page: Page, ms: number) {
  return page.evaluate(async (ms) => {
    const mm = (window as any).__mm
    const g = mm.graves
    const head = g.root.getChildTransformNodes(false).find((n: any) => n.name === 'head') // the camera node is 'head' too
    const rows: { t: number; p: number[]; ok: boolean }[] = []
    const watch = mm.scene.onAfterRenderObservable.add(() => {
      head.computeWorldMatrix(true)
      const p = head.getAbsolutePosition()
      const c = mm.debugCharacter()
      const steady = (c.clip === 'idle' || c.clip === 'listen') && (c.weights[c.clip] ?? 0) > 0.95
      rows.push({ t: performance.now(), p: [p.x * 1000, p.y * 1000, p.z * 1000], ok: steady })
    })
    await new Promise((resolve) => setTimeout(resolve, ms))
    mm.scene.onAfterRenderObservable.remove(watch)
    let maxStep = 0, maxSpeed = 0, flips = 0, counted = 0
    let previous: number[] | null = null
    for (let i = 2; i < rows.length; i++) {
      if (!rows[i].ok || !rows[i - 1].ok || !rows[i - 2].ok) { previous = null; continue }
      const v = [0, 1, 2].map((k) => (rows[i].p[k] - rows[i - 1].p[k]) / ((rows[i].t - rows[i - 1].t) / 1000))
      maxStep = Math.max(maxStep, Math.hypot(...[0, 1, 2].map((k) => rows[i].p[k] - rows[i - 1].p[k])))
      maxSpeed = Math.max(maxSpeed, Math.hypot(...v))
      if (previous && Math.hypot(...v) > 2 && Math.hypot(...previous) > 2 && v.reduce((s, x, k) => s + x * previous![k]!, 0) < 0) flips++
      previous = v
      counted++
    }
    const span = (rows.at(-1)!.t - rows[0]!.t) / 1000
    const countedSeconds = (counted / Math.max(1, rows.length)) * span
    return { frames: counted, fps: Math.round(rows.length / span), maxStepMm: +maxStep.toFixed(2), maxSpeedMmS: Math.round(maxSpeed),
      reversalsPerSecond: +(flips / Math.max(0.1, countedSeconds)).toFixed(1) }
  }, ms)
}

async function setFrameCap(page: Page, cap: 0 | 30 | 60) {
  await page.evaluate((cap) => {
    const key = 'mm-settings-v1'
    const saved = JSON.parse(localStorage.getItem(key) ?? '{}')
    localStorage.setItem(key, JSON.stringify({ ...saved, frameCap: cap }))
  }, cap)
}

/** Walking speed over about three seconds of his round, counting only time spent in the walk cycle. */
async function walkingSpeed(page: Page) {
  let travelled = 0
  let walkingTime = 0
  const feet: number[] = []
  let previous = await butler(page)
  let previousAt = Date.now()
  for (let i = 0; i < 14; i++) {
    await page.waitForTimeout(250)
    const now = await butler(page)
    const at = Date.now()
    if (previous.clip === 'walk' && now.clip === 'walk' && (now.weights.walk ?? 0) > 0.9) {
      travelled += Math.hypot(now.position[0]! - previous.position[0]!, now.position[2]! - previous.position[2]!)
      walkingTime += (at - previousAt) / 1000
      feet.push((await body(page)).feet)
    }
    previous = now
    previousAt = at
  }
  return { speed: walkingTime > 1 ? travelled / walkingTime : 0, feet }
}

test('Arthur Graves stands, looks, walks, listens and talks uncapped and at 60 and 30 FPS', async ({ page }) => {
  test.setTimeout(420_000)
  await signInPlaytester(page)
  await newCase(page) // questions to ask (both frame caps share this case)
  const summary: string[] = []

  for (const cap of [0, 60, 30] as const) { // 0: as fast as the screen allows (165 Hz on the test PC)
    await setFrameCap(page, cap)
    await enterGame(page)
    await page.waitForFunction(() => (window as any).__mm.debugCharacter() !== null)

    // The whole character arrived: every animation, the face shapes, standing upright with his feet on the boards.
    const first = await butler(page)
    expect(first.groups).toEqual(expect.arrayContaining(
      ['idle', 'listen', 'walk', 'talk', 'turn_left', 'turn_right', 'reach']))
    expect(first.morphTargets).toBeGreaterThanOrEqual(40)
    // Standing (sampled through his idle): a foot on the floor every moment, head at a man's height.
    const standing: number[] = []
    for (let i = 0; i < 8; i++) {
      await page.waitForTimeout(300)
      const now = await body(page)
      standing.push(now.feet)
      // Upright: the head joint near its rest height (1.58 m; he stands relaxed, so a little lower).
      expect(now.head).toBeGreaterThan(1.45)
      expect(now.head).toBeLessThan(1.65)
    }
    expect(standing.every(planted), `foot heights while standing: ${standing.join(', ')}`).toBe(true)
    const still = await headSmoothness(page, 2500)
    console.log(`cap ${cap}: standing head ${JSON.stringify(still)}`)
    expect(still.frames, 'frames sampled while he stands').toBeGreaterThan(30)
    expect(still.maxSpeedMmS, 'standing: his head never jumps between two frames (250 mm/s is 1.5 mm in a 6 ms frame)').toBeLessThan(250)
    expect(still.reversalsPerSecond, 'standing: no zig-zag').toBeLessThan(4)

    // From the doorway he notices the detective and follows them with his head (he faces the room from the hearth).
    let b = await butler(page)
    await face(page, b.position[0]!, 1.45, b.position[2]!)
    await page.waitForFunction(() => (window as any).__mm.debugCharacter().look > 0.9, null, { timeout: 5000 })
    await page.waitForTimeout(800)
    const across = { gaze: await eyeContact(page) }
    expect(across.gaze, 'degrees between his face and the detective, from across the room').toBeLessThan(20)
    await savePicture(`${shots}05-butler-${cap}fps.png`, await page.screenshot())

    // Walking up beside him (round the far side of the armchair): he turns to the detective and listens.
    await walkTo(page, -2.9, 2.9, 0.35)
    await page.waitForTimeout(1500)
    b = await butler(page)
    await face(page, b.position[0]!, 1.45, b.position[2]!)
    try {
      await expect(prompt(page)).toHaveText(/Talk to Arthur Graves/)
    } catch (error) {
      const aim = await page.evaluate(() => {
        const mm = (window as any).__mm
        const ray = mm.scene.activeCamera.getForwardRay(4)
        const hits = mm.scene.multiPickWithRay(ray, (m: any) => m.isPickable && m.isEnabled()) ?? []
        return { player: mm.debugState(), butler: mm.debugCharacter(),
          hits: hits.map((h: any) => [h.pickedMesh?.name, Math.round(h.distance * 100) / 100]) }
      })
      console.log(JSON.stringify(aim))
      throw error
    }
    b = await butler(page)
    expect(b.clip).toBe('listen')
    // His look eases in and dips while his body turns to the newcomer, so wait for it as from across the room.
    await page.waitForFunction(() => (window as any).__mm.debugCharacter().look > 0.9, null, { timeout: 5000 })
    const close = { gaze: await eyeContact(page) }
    expect(close.gaze, 'degrees between his face and the detective, up close').toBeLessThan(15)
    const listening = await headSmoothness(page, 2500)
    console.log(`cap ${cap}: listening head ${JSON.stringify(listening)}`)
    expect(listening.frames, 'frames sampled while he listens').toBeGreaterThan(30)
    expect(listening.maxSpeedMmS, 'listening: his head never jumps between two frames').toBeLessThan(250)
    expect(listening.reversalsPerSecond, 'listening: no zig-zag').toBeLessThan(4)

    // Talking: the question box takes the keyboard (the E that opened it is not typed), the reply streams in and
    // his lips move with it.
    await press(page, 'e')
    const talk = page.locator('.talk')
    await expect(talk).toBeVisible()
    const box = page.getByLabel('Your question')
    await expect(box).toBeFocused()
    await expect(box).toHaveValue('')
    await box.fill("Where were you at ten o'clock last night?")
    await box.press('Enter')
    await page.waitForFunction(() => (window as any).__mm.debugCharacter().speaking === true, null, { timeout: 30_000 })
    // The talk gestures cross-fade in (a frame hitch as the reply starts can slow them), so wait for them.
    await page.waitForFunction(() => (window as any).__mm.debugCharacter().clip === 'talk', null, { timeout: 2000 })
    const speaking = await butler(page)
    expect(Object.keys(speaking.face).some((k) => k.startsWith('viseme_') || k === 'jawOpen')).toBe(true)
    expect(speaking.clip).toBe('talk')
    await savePicture(`${shots}06-conversation-${cap}fps.png`, await page.screenshot())
    await expect(box).toBeEnabled({ timeout: 30_000 })
    const said = (await page.locator('.talk .said').textContent())?.trim() ?? ''
    expect(said.length).toBeGreaterThan(10)
    await page.keyboard.press('Escape')
    await expect(talk).toHaveCount(0)

    // His round: step away across the room and he walks to the window at the speed of his stride (the same at
    // both frame caps, so the walk is frame-rate independent).
    await walkTo(page, -3.3, 0.0, 0.4)
    await walkTo(page, 2.5, -0.5, 0.4)
    await page.evaluate(() => (window as any).__mm.debugPatrolNow())
    await page.waitForFunction(() => (window as any).__mm.debugCharacter().clip === 'walk', null, { timeout: 8000 })
    const { speed, feet } = await walkingSpeed(page)
    expect(feet.every(walkingFoot), `foot heights while walking: ${feet.join(', ')}`).toBe(true)
    // The walk's own pace with the feet locked (about 1.15 m/s), the same at both frame caps.
    expect(speed).toBeGreaterThan(0.9)
    expect(speed).toBeLessThan(1.3)
    b = await butler(page)
    await face(page, b.position[0]!, 1.2, b.position[2]!)
    // Let the turn reach the screen: with the 30 fps cap the canvas is redrawn only every 33 ms, and a picture taken
    // at once showed the last frame before the turn (the east wall instead of him).
    await page.waitForTimeout(150)
    // Where both were for this picture.
    const me = await state(page)
    const eye = await page.evaluate(() => { const c = (window as any).__mm.player.camera; const p = c.globalPosition
      return `${p.x.toFixed(2)}, ${p.y.toFixed(2)}, ${p.z.toFixed(2)}, field of view ${(c.fov * 180 / Math.PI).toFixed(1)}` })
    console.log(`07 at cap ${cap}: butler at ${b.position.join(', ')} (${b.clip}), detective at ${me.x.toFixed(2)}, ${me.z.toFixed(2)}; eye ${eye}`)
    await savePicture(`${shots}07-butler-walking-${cap}fps.png`, await page.screenshot())

    // Frame rate with him in view.
    await page.waitForTimeout(2500)
    b = await butler(page)
    await face(page, b.position[0]!, 1.2, b.position[2]!)
    await page.waitForTimeout(2000)
    const fps = (await state(page)).fps
    if (cap === 30) {
      expect(fps).toBeGreaterThan(25)
      expect(fps).toBeLessThan(32)
    } else {
      expect(fps).toBeGreaterThan(40)
    }
    const suspect = await page.evaluate(() => (window as any).__mm.view?.suspects?.some((s: any) => s.id === 'graves'))
    summary.push(`cap ${cap}: ${fps.toFixed(1)} fps facing him, walk ${speed.toFixed(2)} m/s, ` +
      `feet ${Math.min(...standing, ...feet).toFixed(3)} to ${Math.max(...standing, ...feet).toFixed(3)} m, ` +
      `gaze ${across.gaze} and ${close.gaze} degrees, ${suspect ? 'suspect (model reply)' : 'not a suspect (scripted reply)'}: "${said.slice(0, 80)}"`)
  }
  console.log(summary.join('\n'))
})
