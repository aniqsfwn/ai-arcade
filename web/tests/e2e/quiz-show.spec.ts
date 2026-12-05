// Quiz Showdown's show at /games/quiz as a player sees it at 1920 x 1080, through the real service (practice model),
// the arcade's proxy and the gateway. The tests share one test player, and the service keeps one open game per
// player, so each test carries on with the open game or starts one.
// 1. one round with the four review pictures (question, answer picked, reveal, score after it); the test plays like a
//    player who knows the answer (it looks the question up in the practice bank); every reply is checked for leaks;
// 2. the A to D keys; 3. an answer whose reply is lost is resent with the same nonce and counts once;
// 4. a refresh in the middle of a round resumes it with the server's time;
// 5. a whole game from the sign-in form to the leaderboard showing the result, counting the page's reads;
// 6. the final screens for "Pip wins" and a shared win (the finished game's view with its outcome fields rewritten
//    on the way to the page, since who wins a real game is down to chance).
// Pictures and numbers go to var/pictures/quiz/phase9-show-v1/.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { signIn, signInWithTheForm } from './quiz-helpers'

const shots = fileURLToPath(new URL('../../../var/pictures/quiz/phase9-show-v1/', import.meta.url))
mkdirSync(shots, { recursive: true })
const bank = JSON.parse(readFileSync(fileURLToPath(new URL('../../../games/quiz/app/data/bank.json', import.meta.url)), 'utf8'))
  .questions as { text: string, options: string[] }[]
// the development server's error toast (another builder's file failing to compile) is not part of the game
const SHOT = { style: 'my-bad-overlay, [data-my-bad-root] { display: none !important; }' }
const NOTE = 'Measured on the target PC (i5-10400F, RTX 3060 12 GB, 16 GB, 2560 x 1440 at 165 Hz), headed Edge, frame rate capped at 60 by ?fps=60, other builders working at the same time.'

type Studio = {
  ready: Promise<void>, stats(): Record<string, unknown> & { drawCalls: number, triangles: number, headPixels: number, shot: string },
  contestant: { blinking: boolean }, host: { blinking: boolean },
}
type Round = { n: number, phase: string, result?: unknown, contestants?: Record<string, Record<string, unknown>> }

test.use({ viewport: { width: 1920, height: 1080 } })
test.describe.configure({ mode: 'serial' })

const answers = (page: Page) => page.getByRole('group', { name: 'Answers' })
const finalHeading = (page: Page) => page.locator('section.final h2')

async function openStudio(page: Page, path = '/games/quiz?fps=60') {
  await page.goto(path)
  // a first load after the dev server starts may reload once while Vite bundles new dependencies
  await expect.poll(() => page.evaluate(() => (window as unknown as { __quizStudio?: unknown }).__quizStudio !== undefined)
    .catch(() => false), { timeout: 120_000 }).toBe(true)
  await page.evaluate(async () => {
    const s = (window as unknown as { __quizStudio: Studio }).__quizStudio
    await s.ready
    s.contestant.blinking = false
    s.host.blinking = false
  })
}

/** The page's panel `what` covers none of the podium displays (the contestants' and the player's console) as the
 * studio projects them in the current shot. */
async function expectClearOfDisplays(page: Page, what: ReturnType<Page['locator']>) {
  const box = await what.boundingBox()
  const canvas = await page.locator('canvas.view').boundingBox()
  const rects = await page.evaluate(() => (window as unknown as { __quizStudio: { displayRects(): Record<string, { left: number, top: number, right: number, bottom: number }> } })
    .__quizStudio.displayRects())
  expect(Object.keys(rects).length).toBeGreaterThanOrEqual(3)
  const covered = Object.entries(rects).filter(([, r]) => box!.x < canvas!.x + r.right && box!.x + box!.width > canvas!.x + r.left
    && box!.y < canvas!.y + r.bottom && box!.y + box!.height > canvas!.y + r.top).map(([id]) => id)
  expect(covered, 'podium displays under the panel').toEqual([])
}

/** Starts a game, or lets the open one resume (the start panel shows only when there is none). */
async function startOrResume(page: Page) {
  const start = page.getByRole('button', { name: 'Start the show' })
  const playAgain = page.getByRole('button', { name: 'Play again' })
  await expect(start.or(playAgain).or(page.getByRole('timer')).or(page.getByText('Get ready…'))
    .or(page.getByText('✓ Correct')).first()).toBeVisible({ timeout: 40_000 })
  if (await start.isVisible()) await start.click()
  else if (await playAgain.isVisible()) await playAgain.click()
  await expect(start.or(playAgain)).toHaveCount(0, { timeout: 30_000 })  // the new game is on before going on
  await skipOpening(page)
}

/** These tests are about the rounds: past the opening (it has its own test) as soon as the questions are ready. */
async function skipOpening(page: Page) {
  const skip = page.getByRole('button', { name: 'Skip the opening' })
  if (await skip.isVisible().catch(() => false)) await skip.click()
}

/** Waits for the next question to be open for answers (or the final screen). */
async function nextQuestion(page: Page): Promise<'answer' | 'final'> {
  let next: 'wait' | 'answer' | 'final' = 'wait'
  await expect.poll(async () => {
    await skipOpening(page)
    if (await finalHeading(page).isVisible()) next = 'final'
    // isEnabled waits for the button to exist: a short timeout, since the final screen has none
    else if (await answers(page).getByRole('button').first().isEnabled({ timeout: 200 }).catch(() => false)) next = 'answer'
    return next
  }, { timeout: 70_000, intervals: [250] }).not.toBe('wait')
  return next as 'answer' | 'final'
}

/** A question open for answers, starting a new game if the open one has just ended. */
async function aQuestion(page: Page) {
  await startOrResume(page)
  if (await nextQuestion(page) === 'final') {
    await startOrResume(page)
    if (await nextQuestion(page) === 'final') throw new Error('no question opened')
  }
}

async function playToTheEnd(page: Page) {
  for (let round = 0; round < 6; round++) {
    if (await nextQuestion(page) === 'final') return
    await answers(page).getByRole('button').first().click()
    await expect(page.getByText('✓ Correct')).toBeVisible({ timeout: 40_000 })
  }
  await expect(finalHeading(page)).toBeVisible({ timeout: 30_000 })
}

/** Errors on the page. The dev server watches the whole shared app, and other builders edit their own files while
 * these tests run: its live-reload messages about files that are not Quiz Showdown's are not this game's errors. */
function watchForErrors(page: Page): string[] {
  const errors: string[] = []
  const elsewhere = (text: string) => text.includes('[vite]') && !/quiz/i.test(text)
  page.on('pageerror', (e) => { if (!elsewhere(String(e))) errors.push(String(e)) })
  page.on('console', (m) => { if (m.type() === 'error' && !elsewhere(m.text())) errors.push(m.text()) })
  return errors
}

test('the show: question, answer, reveal, score', async ({ page }) => {
  const errors = watchForErrors(page)
  const leaks: string[] = []
  page.on('response', async (response) => {
    if (!response.url().includes('/api/games/quiz/')) return
    const body = await response.json().catch(() => null) as { rounds?: Round[] } | null
    for (const r of body?.rounds ?? []) {
      if (r.phase !== 'locked' && (r.result !== undefined || JSON.stringify(r).includes('"correct"'))) leaks.push(`round ${r.n}`)
      for (const c of Object.values(r.contestants ?? {})) if ('pick' in c) leaks.push(`pick in round ${r.n}`)
    }
  })
  await signIn(page)
  await openStudio(page)
  await aQuestion(page)
  await page.waitForTimeout(1200)
  const question = (await page.locator('.card .question').textContent())?.trim() ?? ''
  const known = bank.find((q) => q.text === question)
  expect(known, `the question "${question}" is in the practice bank`).toBeTruthy()
  const numbers: Record<string, unknown> = {
    question: await page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.stats()),
  }
  const q = numbers.question as { shot: string, headPixels: number, drawCalls: number }
  expect(q.shot).toBe('question:rookie')
  expect(q.headPixels).toBeGreaterThanOrEqual(120)
  await page.screenshot({ path: `${shots}01-question.png`, ...SHOT })
  // the question shot moves on to the next contestant after a few seconds
  await expect.poll(() => page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.stats().shot),
    { timeout: 10_000 }).toBe('question:professor')
  await page.waitForTimeout(400)
  numbers.question_ada = await page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.stats())
  expect((numbers.question_ada as { headPixels: number }).headPixels).toBeGreaterThanOrEqual(120)
  await page.screenshot({ path: `${shots}01b-question-ada.png`, ...SHOT })

  const before = Number(await page.locator('.scoreboard .you strong').textContent())
  const escaped = known!.options[0]!.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  await answers(page).getByRole('button', { name: new RegExp(`^[ABCD]\\s+${escaped}(\\s|$)`) }).click()
  await expect(page.getByText('Locked in. Waiting for the buzzer…')).toBeVisible()
  await page.waitForTimeout(600)
  await page.screenshot({ path: `${shots}02-answer-picked.png`, ...SHOT })

  const strip = page.getByRole('region', { name: /result$/ })
  await expect(strip.getByText('✓ Correct')).toBeVisible({ timeout: 40_000 })
  await expect(strip.getByText(/Your answer: [ABCD], right/)).toBeVisible()
  await page.waitForTimeout(1800)
  // the sound followed the round: started by the player's click, the selection, the answer, the right-answer sting
  // and applause; the host's lines were given to the voice (spoken only where an on-device voice exists)
  numbers.sound = await page.evaluate(() => {
    const s = (window as unknown as { __quizSound: { unlocked: boolean, played: string[], spoken: unknown[], mood: string } }).__quizSound
    return { unlocked: s.unlocked, played: s.played, spoken: s.spoken.length, mood: s.mood,
      voices: speechSynthesis.getVoices().filter((v) => v.localService).map((v) => v.name) }
  })
  const heard = numbers.sound as { unlocked: boolean, played: string[], spoken: number }
  expect(heard.unlocked).toBe(true)
  expect(heard.played).toEqual(expect.arrayContaining(['select', 'submit', 'correct', 'applause']))
  expect(heard.spoken).toBeGreaterThan(0)
  numbers.reveal = await page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.stats())
  expect((numbers.reveal as { shot: string }).shot).toBe('wide')
  // the frame rule on the target PC, in the busiest view (the wide shot, the whole cast and set): 60 a second with
  // the 60 cap, the 95th-percentile frame under 20 ms; triangles and draw calls are recorded as information
  const wide = numbers.reveal as { fps: number, frameGapP95Ms: number }
  expect(wide.fps).toBeGreaterThanOrEqual(58)
  expect(wide.frameGapP95Ms).toBeLessThan(20)
  await expectClearOfDisplays(page, strip)
  await page.screenshot({ path: `${shots}03-reveal.png`, ...SHOT })

  await expect.poll(async () => Number(await page.locator('.scoreboard .you strong').textContent())).toBeGreaterThan(before)
  await expect(page.getByText('Get ready…').or(finalHeading(page)).first()).toBeVisible({ timeout: 20_000 })
  await page.waitForTimeout(1500)
  await page.screenshot({ path: `${shots}04-score-after.png`, ...SHOT })
  writeFileSync(`${shots}show_stats.json`, JSON.stringify({ ...numbers, viewport: page.viewportSize(), note: NOTE }, null, 1))
  expect(leaks).toEqual([])
  expect(errors).toEqual([])
})

test('the A to D keys pick an answer', async ({ page }) => {
  const errors = watchForErrors(page)
  await signIn(page)
  await openStudio(page)
  await aQuestion(page)
  await page.keyboard.press('c')
  const c = answers(page).getByRole('button', { name: /^C\s/ })
  await expect(c).toHaveAttribute('aria-pressed', 'true')
  await expect(c).toContainText('Your answer')
  await expect(page.getByText('Locked in. Waiting for the buzzer…')).toBeVisible()
  await page.keyboard.press('a') // a second key changes nothing
  await expect(c).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('region', { name: /result$/ }).getByText(/Your answer: C,/)).toBeVisible({ timeout: 40_000 })
  expect(errors).toEqual([])
})

test('an answer whose reply is lost is resent and counts once', async ({ page }) => {
  const errors = watchForErrors(page)
  await signIn(page)
  await openStudio(page)
  await aQuestion(page)
  const sent: { nonce: string, option: string, round: number }[] = []
  await page.route('**/api/games/quiz/games/*/answer', async (route) => {
    sent.push(route.request().postDataJSON())
    if (sent.length === 1) {
      await route.fetch()            // the service receives and records the answer...
      await route.abort('failed')    // ...but the reply never reaches the page
    } else {
      await route.continue()
    }
  })
  const gameId = await page.evaluate(async () => {
    const { games } = await (await fetch('/api/games/quiz/games')).json() as { games: { id: string, status: string }[] }
    return games.find((g) => g.status === 'playing')!.id
  })
  await answers(page).getByRole('button', { name: /^B\s/ }).click()
  await expect(page.getByText('Locked in. Waiting for the buzzer…')).toBeVisible()
  await expect.poll(() => sent.length, { timeout: 15_000 }).toBe(2)   // the lost reply, then the resend
  expect(sent[1]).toEqual(sent[0])                      // the same nonce, round and option
  await expect(answers(page).getByText('★ Your answer')).toHaveCount(1)
  const view = await page.evaluate(async (id) => (await fetch(`/api/games/quiz/games/${id}`)).json(), gameId) as
    { rounds: { n: number, you?: { option: string } | null }[] }
  expect(view.rounds.find((r) => r.n === sent[0]!.round)?.you).toEqual({ option: 'B' })
  await page.unroute('**/api/games/quiz/games/*/answer')
  // the aborted request is reported by the browser as a failed resource; nothing else may go wrong
  expect(errors.filter((e) => !e.includes('Failed to load resource'))).toEqual([])
})

test('a refresh in the middle of a round resumes it', async ({ page }) => {
  const errors = watchForErrors(page)
  await signIn(page)
  await openStudio(page)
  await aQuestion(page)
  const question = await page.locator('.card .question').textContent()
  const left = Number(await page.locator('.timer .seconds').textContent())
  await page.waitForTimeout(1500)
  await openStudio(page)                                   // the refresh
  await expect(page.locator('.card .question')).toHaveText(question!, { timeout: 30_000 })
  const after = Number(await page.locator('.timer .seconds').textContent())
  expect(after).toBeLessThan(left)                         // the countdown carried on with the server's time
  expect(after).toBeGreaterThan(0)
  await answers(page).getByRole('button', { name: /^D\s/ }).click()
  await expect(page.getByText('Locked in. Waiting for the buzzer…')).toBeVisible()
  expect(errors).toEqual([])
})

test('a whole game, from the sign-in form to the leaderboard', async ({ page }) => {
  test.setTimeout(480_000)
  await signInWithTheForm(page)            // (the sign-in page's own 401s before signing in are expected)
  const errors = watchForErrors(page)
  type Board = { me: { points: number, games_finished: number } | null }
  const board = async () => page.evaluate(async () => (await fetch('/api/leaderboard/quiz')).json()) as Promise<Board>
  await openStudio(page)
  await startOrResume(page)
  await playToTheEnd(page)                                 // finishes a game left open by the tests before
  const before = (await board()).me ?? { points: 0, games_finished: 0 }

  const reads: number[] = []
  page.on('request', (r) => {
    if (r.method() === 'GET' && r.url().includes('/api/games/quiz/')) reads.push(Date.now())
  })
  await page.getByRole('button', { name: 'Play again' }).click()   // a fresh game, played to the end
  await expect(finalHeading(page)).toHaveCount(0, { timeout: 30_000 })
  const started = Date.now()
  await playToTheEnd(page)
  const minutes = (Date.now() - started) / 60_000
  let busiest = 0
  for (const t of reads) busiest = Math.max(busiest, reads.filter((u) => u >= t && u < t + 60_000).length)
  const totals = (await page.locator('.final .totals').textContent()) ?? ''
  const points = Number(/You (\d+)/.exec(totals)?.[1])

  await page.getByRole('link', { name: 'See the leaderboard' }).click()
  await expect(page.getByRole('heading', { name: 'Quiz Showdown leaderboard' })).toBeVisible()
  await expect.poll(async () => (await board()).me?.games_finished, { timeout: 30_000 }).toBe(before.games_finished + 1)
  expect((await board()).me!.points).toBe(before.points + points)
  await page.reload()
  await expect(page.locator('tr.me').or(page.locator('.mine')).first()).toBeVisible({ timeout: 30_000 })

  writeFileSync(`${shots}reads.json`, JSON.stringify({ game_minutes: Math.round(minutes * 100) / 100, reads: reads.length,
    busiest_minute: busiest, gateway_limit_per_minute: 120, note: NOTE }, null, 1))
  expect(busiest).toBeLessThan(60)
  expect(errors).toEqual([])
})

test('the final screens: Pip wins, and a shared win', async ({ page }) => {
  const errors = watchForErrors(page)
  await signIn(page)
  await page.goto('/')
  const finished = await page.evaluate(async () => {
    const { games } = await (await fetch('/api/games/quiz/games')).json() as { games: { id: string, status: string }[] }
    return games.find((g) => g.status === 'finished')!.id
  })
  // the page is told the finished game is still open, so it loads it; its outcome is rewritten on the way
  await page.route('**/api/games/quiz/games', (route) => route.request().method() === 'GET'
    ? route.fulfill({ json: { games: [{ id: finished, status: 'playing' }] } })
    : route.continue())
  const outcomes = {
    pip: { scores: { player: [200, 2], rookie: [300, 3] }, winner: { ids: ['rookie'], you_won: false, shared: false },
      closing: "That's the show! Not your night tonight, but come back and take the crown!", heading: 'Pip wins!' },
    shared: { scores: { player: [300, 3], rookie: [300, 3] }, winner: { ids: ['player', 'rookie'], you_won: true, shared: true },
      closing: "It's a tie at the top! You share the Quiz Showdown crown tonight!", heading: 'A shared win!' },
  }
  for (const [name, o] of Object.entries(outcomes)) {
    await page.unroute(`**/api/games/quiz/games/${finished}`)
    await page.route(`**/api/games/quiz/games/${finished}`, async (route) => {
      const response = await route.fetch()
      const view = await response.json()
      for (const [who, [points, correct]] of Object.entries(o.scores)) {
        view.scores[who] = { points, correct, wrong: 5 - correct!, unanswered: 0 }
      }
      view.winner = o.winner
      view.closing = o.closing
      await route.fulfill({ response, json: view })
    })
    await openStudio(page)
    await expect(page.getByRole('heading', { name: o.heading })).toBeVisible({ timeout: 30_000 })
    await expect(page.getByRole('link', { name: 'See the leaderboard' })).toBeVisible()
    await page.waitForTimeout(1500)
    await expectClearOfDisplays(page, page.locator('section.final'))
    await page.screenshot({ path: `${shots}${name === 'pip' ? '05-final-pip-wins' : '06-final-shared'}.png`, ...SHOT })
  }
  // a refused "Play again" (the gateway's limit of new games an hour) says why, on the final panel
  await page.unroute('**/api/games/quiz/games')
  await page.route('**/api/games/quiz/games', (route) => route.request().method() === 'POST'
    ? route.fulfill({ status: 429, headers: { 'retry-after': '120' }, json: { error: 'Too many requests.' } })
    : route.continue())
  await page.getByRole('button', { name: 'Play again' }).click()
  await expect(page.getByRole('alert')).toContainText('Try again in 120 seconds')
  await expect(page.getByRole('button', { name: 'Play again' })).toBeEnabled()
  await page.unrouteAll()
  await page.getByRole('link', { name: 'See the leaderboard' }).click()
  await expect(page.locator('tr.me').or(page.locator('.mine')).first()).toBeVisible({ timeout: 30_000 })
  await page.screenshot({ path: `${shots}07-leaderboard.png`, ...SHOT })
  // the browser logs the stubbed 429 above as a failed resource; that one is expected
  expect(errors.filter((e) => !e.includes('status of 429'))).toEqual([])
})

test('the opening plays while the questions are written, with honest progress', async ({ page }) => {
  const errors = watchForErrors(page)
  await signIn(page)
  await openStudio(page)
  const start = page.getByRole('button', { name: 'Start the show' })
  const playAgain = page.getByRole('button', { name: 'Play again' })
  // finish any game left open, so this test sees a fresh opening
  await expect(start.or(playAgain).or(page.getByRole('timer')).or(page.getByText('Get ready…'))
    .or(page.getByText('✓ Correct')).or(page.getByText(/Writing tonight/)).first()).toBeVisible({ timeout: 40_000 })
  if (!(await start.isVisible()) && !(await playAgain.isVisible())) await playToTheEnd(page)
  await (await start.isVisible() ? start : playAgain).click()
  const progress = page.getByRole('progressbar', { name: 'Questions ready' })
  await expect(progress).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText(/Writing tonight's questions… \d of 5 ready|Tonight's questions are ready/)).toBeVisible()
  await expect(page.locator('.caption').getByText(/welcome to Quiz Showdown/)).toBeVisible({ timeout: 15_000 })
  await page.waitForTimeout(1200)
  await page.screenshot({ path: `${shots}08-opening-host.png`, ...SHOT })
  await expect(page.locator('.caption').getByText(/Ada Quill, the Professor/)).toBeVisible({ timeout: 30_000 })
  await page.waitForTimeout(900)
  await page.screenshot({ path: `${shots}09-opening-introduction.png`, ...SHOT })
  // the opening ends on its own once the questions are ready, and the first round begins
  await expect(page.getByText('Get ready…')).toBeVisible({ timeout: 60_000 })
  expect(errors).toEqual([])
})

test('two tabs on one game: an answer from one shows in the other, a second answer is refused, it counts once', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 1920, height: 1080 } })
  const one = await context.newPage()
  const two = await context.newPage()
  const errorsOne = watchForErrors(one)
  const errorsTwo = watchForErrors(two)
  const answersFromTwo: number[] = []
  two.on('response', (r) => { if (r.url().endsWith('/answer')) answersFromTwo.push(r.status()) })
  await signIn(one) // the two tabs share the context's cookies: one player
  await openStudio(one)
  await aQuestion(one)
  await openStudio(two) // the second tab resumes the same open game
  await skipOpening(two)
  expect(await nextQuestion(two)).toBe('answer')
  const asked = async (p: Page) => (await p.locator('.card .question').textContent())?.trim()
  expect(await asked(two)).toBe(await asked(one))
  const before = Number(await one.locator('.scoreboard .you strong').textContent())
  // the first tab answers; the second, not yet told, answers too, with another option: the service refuses it
  await answers(one).getByRole('button').nth(0).click()
  await expect(one.getByText('Locked in. Waiting for the buzzer…')).toBeVisible()
  await answers(two).getByRole('button').nth(1).click({ timeout: 2_000 }).catch(() => undefined)
  await expect.poll(() => answersFromTwo.length > 0 || answers(two).getByRole('button').first().isDisabled(), { timeout: 5_000 }).toBe(true)
  expect(answersFromTwo.every((status) => status === 409)).toBe(true)
  // the second tab catches up with the server: the first tab's answer is the one it shows, and both see one reveal
  await expect(answers(two).getByRole('button').first()).toBeDisabled({ timeout: 5_000 })
  await expect(answers(two).locator('.answer.picked')).toHaveCount(1)
  expect(await answers(two).locator('.answer.picked .letter').textContent()).toBe('A')
  await expect(one.getByText('✓ Correct')).toBeVisible({ timeout: 40_000 })
  await expect(two.getByText('✓ Correct')).toBeVisible({ timeout: 10_000 })
  await expect.poll(async () => Number(await two.locator('.scoreboard .you strong').textContent()), { timeout: 5_000 })
    .toBe(Number(await one.locator('.scoreboard .you strong').textContent()))
  const after = Number(await one.locator('.scoreboard .you strong').textContent())
  expect([before, before + 100, before + 200]).toContain(after) // one answer's points at most (200 in the final)
  await two.screenshot({ path: `${shots}12-second-tab.png`, ...SHOT })
  // the refused answer's 409 is expected; anything else is an error
  expect([...errorsOne, ...errorsTwo].filter((e) => !e.includes('409'))).toEqual([])
  await context.close()
})

test('2560 x 1440: the busiest view holds the rule, the faces are big enough, the reveal clears the displays', async ({ page }) => {
  await page.setViewportSize({ width: 2560, height: 1440 })
  const errors = watchForErrors(page)
  await signIn(page)
  await openStudio(page)
  await aQuestion(page)
  await page.waitForTimeout(1200)
  const numbers: Record<string, unknown> = {
    question: await page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.stats()),
  }
  expect((numbers.question as { headPixels: number }).headPixels).toBeGreaterThanOrEqual(120)
  await page.screenshot({ path: `${shots}10-question-2560.png`, ...SHOT })
  await answers(page).getByRole('button').first().click()
  const strip = page.getByRole('region', { name: /result$/ })
  await expect(strip.getByText('✓ Correct')).toBeVisible({ timeout: 40_000 })
  await page.waitForTimeout(1800)
  numbers.reveal = await page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.stats())
  const wide = numbers.reveal as { shot: string, fps: number, frameGapP95Ms: number, canvas: { width: number } }
  expect(wide.shot).toBe('wide')
  expect(wide.canvas.width).toBe(2560)
  expect(wide.fps).toBeGreaterThanOrEqual(58)
  expect(wide.frameGapP95Ms).toBeLessThan(20)
  await expectClearOfDisplays(page, strip)
  await page.screenshot({ path: `${shots}11-reveal-2560.png`, ...SHOT })
  writeFileSync(`${shots}show_stats_2560.json`, JSON.stringify({ ...numbers, viewport: page.viewportSize(), note: NOTE }, null, 1))
  expect(errors).toEqual([])
})
