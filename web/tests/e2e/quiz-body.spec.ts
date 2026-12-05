// Quiz Showdown's body motion (web/app/quiz/body.ts) in the studio at 1920 x 1080, through the real page: the
// contestants' hands rest on their podiums (each wrist within 3 cm of the point the reach aimed at), every
// performance plays and settles back, and pictures of each one (contestants in their question shot, the host in hers)
// with the page's panels hidden. Pictures go to var/pictures/quiz/phase9-show-v1/ (r-*.png).
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import sharp from 'sharp'
import { fileURLToPath } from 'node:url'
import { signIn } from './quiz-helpers'

const shots = fileURLToPath(new URL('../../../var/pictures/quiz/phase9-show-v1/', import.meta.url))
mkdirSync(shots, { recursive: true })
// the page's own panels (start panel, captions) and the dev server's error toast are not part of these pictures
const BARE = { style: '.show, my-bad-overlay, [data-my-bad-root] { display: none !important; }' }

type Who = { perform(name: string, o?: { hold?: number, side?: 1 | -1 }): void, talkFor(s: number, e?: string): void,
  body: { busy(name?: string): boolean, last: { name: string } | null } }
type Studio = { ready: Promise<void>, setShot(s: string): void, host: Who & { blinking: boolean },
  contestants: Record<string, Who & { blinking: boolean, handPoseErrors: Record<string, number> }>,
  reachErrors: Record<string, Record<'l' | 'r', number>>, silhouette(on: boolean): void }

test.use({ viewport: { width: 1920, height: 1080 } })

async function openStudio(page: Page) {
  await page.goto('/games/quiz?fps=60')
  await expect.poll(() => page.evaluate(() => (window as unknown as { __quizStudio?: unknown }).__quizStudio !== undefined)
    .catch(() => false), { timeout: 120_000 }).toBe(true)
  await page.evaluate(async () => {
    const s = (window as unknown as { __quizStudio: Studio }).__quizStudio
    await s.ready
    for (const c of [s.host, ...Object.values(s.contestants)]) c.blinking = false
  })
}

/** Starts `name` on `who` in `shot`, pictures it `at` seconds in, checks it is playing then and over by `done`. */
async function perform(page: Page, who: string, shot: string, name: string, at: number, done: number, options: { hold?: number, side?: 1 | -1 } = {}) {
  await page.evaluate(([who, shot]) => (window as unknown as { __quizStudio: Studio }).__quizStudio.setShot(shot as string), [who, shot])
  await page.waitForTimeout(900) // the previous performance settles
  await page.evaluate(([who, name, options]) => {
    const s = (window as unknown as { __quizStudio: Studio }).__quizStudio
    const c = who === 'host' ? s.host : s.contestants[who as string]!
    if (name === 'talk') c.talkFor(3, 'happy')
    else c.perform(name as string, options as { hold?: number, side?: 1 | -1 })
  }, [who, name, options] as const)
  await page.waitForTimeout(at * 1000)
  const playing = await page.evaluate(([who, name]) => {
    const s = (window as unknown as { __quizStudio: Studio }).__quizStudio
    return (who === 'host' ? s.host : s.contestants[who as string]!).body.busy(name === 'talk' ? undefined : name as string)
  }, [who, name])
  if (name !== 'talk') expect(playing, `${who} ${name} playing`).toBe(true)
  await page.screenshot({ path: `${shots}r-${who}-${name}${options.side === -1 ? '-right' : ''}.png`, ...BARE })
  await page.waitForTimeout(Math.max(0, done - at) * 1000)
  const still = await page.evaluate(([who]) => {
    const s = (window as unknown as { __quizStudio: Studio }).__quizStudio
    return (who === 'host' ? s.host : s.contestants[who as string]!).body.busy()
  }, [who])
  expect(still, `${who} ${name} settled`).toBe(false)
}

test('body: hands on the podiums, reactions and the host\'s gestures', async ({ page }) => {
  test.setTimeout(240_000)
  await signIn(page)
  // the studio only: the test player's open game (if any) is not resumed, so the page directs nobody
  await page.route('**/api/games/quiz/games', (route) => route.request().method() === 'GET'
    ? route.fulfill({ json: { games: [] } }) : route.continue())
  await openStudio(page)
  const reach = await page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.reachErrors)
  for (const [id, sides] of Object.entries(reach)) {
    expect(sides.l, `${id} left hand to the podium`).toBeLessThan(0.03)
    expect(sides.r, `${id} right hand to the podium`).toBeLessThan(0.03)
  }
  // the hand-to-face poses of think (chin) and groan (forehead) reach their points
  const faces = await page.evaluate(() => Object.fromEntries(Object.entries((window as unknown as { __quizStudio: Studio })
    .__quizStudio.contestants).map(([id, c]) => [id, c.handPoseErrors])))
  for (const [id, errors] of Object.entries(faces)) {
    expect(Object.keys(errors).length, `${id} hand poses`).toBe(4)
    for (const [pose, error] of Object.entries(errors)) expect(error, `${id} ${pose}`).toBeLessThan(0.07) // about a hand's size
  }
  for (const id of ['rookie', 'professor']) {
    await page.evaluate((shot) => (window as unknown as { __quizStudio: Studio }).__quizStudio.setShot(shot), `question:${id}`)
    await page.waitForTimeout(800)
    await page.screenshot({ path: `${shots}r-${id}-idle.png`, ...BARE })
    await perform(page, id, `question:${id}`, 'think', 0.9, 3.2, { hold: 1.4, side: 1 })
    await perform(page, id, `question:${id}`, 'buzz', 0.27, 1.6)
    await perform(page, id, `question:${id}`, 'cheer', 0.6, 2.4)
    await perform(page, id, `question:${id}`, 'groan', 0.9, 2.6)
  }
  await perform(page, 'host', 'host', 'welcome', 0.8, 2.6)
  await perform(page, 'host', 'host', 'present', 0.9, 2.8, { hold: 1.2, side: 1 })
  await perform(page, 'host', 'host', 'present', 0.9, 2.8, { hold: 1.2, side: -1 })
  await perform(page, 'host', 'host', 'talk', 1.0, 3.4)
  // the skill's readability check, at the real game camera (the wide shot): each moment as the player sees it, the
  // same moment as a flat silhouette, and both small (480 px wide)
  const moments: [string, [string, string, (1 | -1)?][]][] = [
    ['reveal', [['rookie', 'cheer'], ['professor', 'groan'], ['host', 'present', -1]]],
    ['question', [['rookie', 'think', 1], ['professor', 'think', -1]]],
    ['final', [['rookie', 'groan'], ['professor', 'cheer'], ['host', 'welcome']]],
  ]
  for (const [moment, cast] of moments) {
    await page.evaluate((cast) => {
      const s = (window as unknown as { __quizStudio: Studio }).__quizStudio
      s.setShot('wide')
      for (const [who, name, side] of cast) {
        const c = who === 'host' ? s.host : s.contestants[who]!
        c.perform(name, { hold: 2.6, side: side ?? undefined })
      }
    }, cast)
    await page.waitForTimeout(900)
    const look = await page.screenshot({ path: `${shots}r-wide-${moment}.png`, ...BARE })
    await page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.silhouette(true))
    await page.waitForTimeout(150)
    const shape = await page.screenshot({ path: `${shots}r-wide-${moment}-silhouette.png`, ...BARE })
    await page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.silhouette(false))
    await sharp(look).resize({ width: 480 }).toFile(`${shots}r-wide-${moment}-small.png`)
    await sharp(shape).resize({ width: 480 }).toFile(`${shots}r-wide-${moment}-silhouette-small.png`)
    await page.waitForTimeout(3200) // everyone back to rest
  }
})
