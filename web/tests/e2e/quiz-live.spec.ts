// Quiz Showdown with the real model: ONE game, end to end, through the page, the gateway and the quiz service running
// its Google ADK agents on OpenAI (QUIZ_AGENTS_LIVE=true on the service; QUIZ_LIVE_ROUNDS limits how many rounds the
// agents write when the call allowance is small). Skipped unless QUIZ_LIVE_GAME=1, so no other run can spend the
// call allowance; the service counts every call in var/quiz/real-calls.jsonl and refuses past it.
// Pictures of the whole game, in order: the opening (the host, a contestant's introduction), a
// question, a reaction, the reveal, the final screen, the leaderboard.
// Checks: no reply shows a key, an explanation or a contestant's pick before its round is locked; no contestant's
// lock-in line names their own pick; the service logs never hold an explanation; the leaderboard counts the game.
// Measures the time of each player action. Writes var/pictures/quiz/phase9-live-v1/. With QUIZ_GAME_PICTURES=1
// instead (the service on the practice models) it takes the same pictures of a practice game into the folder named by
// QUIZ_PICTURES_DIR (default phase9-game-v1): no real call.
import { expect, test, type Page } from '@playwright/test'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { signIn } from './quiz-helpers'

const live = process.env.QUIZ_LIVE_GAME === '1'
const out = fileURLToPath(new URL(`../../../var/pictures/quiz/${live ? 'phase9-live-v1' : process.env.QUIZ_PICTURES_DIR ?? 'phase9-game-v1'}/`, import.meta.url))
const logs = ['../../../var/logs/quiz.log', '../../../var/quiz/service.log', '../../../var/quiz/service-live.log']
  .map((p) => fileURLToPath(new URL(p, import.meta.url)))
const ledger = fileURLToPath(new URL('../../../var/quiz/real-calls.jsonl', import.meta.url))
const SHOT = { style: 'my-bad-overlay, [data-my-bad-root] { display: none !important; }' }

type Round = { n: number, phase: string, question?: { text: string, options: string[] },
  result?: { correct: string, explanation: string, picks: Record<string, string | null> },
  contestants?: Record<string, { submitted: boolean, line: string | null }> }
type Studio = { stats(): { shot: string } }

test.use({ viewport: { width: 1920, height: 1080 } })
test.skip(!live && process.env.QUIZ_GAME_PICTURES !== '1', 'real model calls: run only on purpose (QUIZ_LIVE_GAME=1)')

const ledgerRows = () => existsSync(ledger)
  ? readFileSync(ledger, 'utf8').split('\n').filter((l) => l.trim()).map((l) => JSON.parse(l) as { cost_usd?: number, agent?: string, parsed?: boolean })
  : []
const shotNow = (page: Page) => page.evaluate(() => (window as unknown as { __quizStudio: Studio }).__quizStudio.stats().shot)

test('one live game: the agents on the real model, end to end, in pictures', async ({ page }) => {
  test.setTimeout(600_000)
  mkdirSync(out, { recursive: true })
  const leaks: string[] = []
  const lines: { round: number, who: string, line: string }[] = []
  const actions: { action: string, ms: number }[] = []
  page.on('response', async (response) => {
    const url = response.url()
    if (!url.includes('/api/games/quiz/games')) return
    const request = response.request()
    const timing = request.timing()
    const path = new URL(url).pathname.replace(/\/games\/quiz\/games\/[^/]+/, '/games/quiz/games/{id}')
    actions.push({ action: `${request.method()} ${path}`, ms: Math.round(timing.responseEnd) })
    const body = await response.json().catch(() => null) as { rounds?: Round[] } | null
    for (const r of body?.rounds ?? []) {
      if (r.phase !== 'locked' && (r.result !== undefined || JSON.stringify(r).includes('"correct"'))) leaks.push(`round ${r.n}`)
      for (const [who, c] of Object.entries(r.contestants ?? {})) {
        if ('pick' in c) leaks.push(`pick in round ${r.n}`)
        if (c.line && !lines.some((l) => l.round === r.n && l.who === who)) lines.push({ round: r.n, who, line: c.line })
      }
    }
  })
  await signIn(page)
  await page.goto('/games/quiz?fps=60')
  await expect.poll(() => page.evaluate(() => (window as unknown as { __quizStudio?: unknown }).__quizStudio !== undefined)
    .catch(() => false), { timeout: 120_000 }).toBe(true)
  const answers = page.getByRole('group', { name: 'Answers' })
  const final = page.locator('section.final h2')
  const starter = page.getByRole('button', { name: 'Start the show' }).or(page.getByRole('button', { name: 'Play again' }))
  const skip = page.getByRole('button', { name: 'Skip the opening' })
  // a game left open by the practice runs is played out first (its questions are already written: no model call)
  await expect(starter.or(page.getByRole('timer')).or(page.getByText('Get ready…')).or(page.getByText('✓ Correct')).or(skip).first())
    .toBeVisible({ timeout: 40_000 })
  if (!(await starter.first().isVisible())) {
    if (await skip.isVisible()) await skip.click()
    for (let i = 0; i < 6 && !(await final.isVisible()); i++) {
      await expect.poll(async () => await final.isVisible()
        || await answers.getByRole('button').first().isEnabled({ timeout: 200 }).catch(() => false), { timeout: 70_000 }).toBe(true)
      if (await final.isVisible()) break
      await answers.getByRole('button').first().click()
      await expect(page.getByText('✓ Correct')).toBeVisible({ timeout: 40_000 })
    }
    await expect(final).toBeVisible({ timeout: 40_000 })
  }
  const board = async () => (await (await page.request.get('/api/leaderboard/quiz')).json()).me as { games_finished: number } | null
  const before = await board()
  const callsBefore = ledgerRows().length
  leaks.length = 0
  lines.length = 0
  actions.length = 0

  // the live game, from Start: the opening plays while the agents write the questions (not skipped)
  const clicked = Date.now()
  await starter.first().click()
  await page.waitForTimeout(5200) // lights up, the host turns to camera and welcomes everyone
  await page.screenshot({ path: `${out}01-opening-host.png`, ...SHOT })
  await expect.poll(() => shotNow(page), { timeout: 30_000 }).toMatch(/^question:/) // a contestant's introduction
  await page.waitForTimeout(1300)
  await page.screenshot({ path: `${out}02-opening-introduction.png`, ...SHOT })
  await expect(page.getByText('Get ready…')).toBeVisible({ timeout: 120_000 })
  const startSeconds = (Date.now() - clicked) / 1000
  let reaction = false
  for (let round = 1; round <= 5; round++) {
    let next = 'wait'
    await expect.poll(async () => {
      if (await final.isVisible()) next = 'final'
      else if (await answers.getByRole('button').first().isEnabled({ timeout: 200 }).catch(() => false)) next = 'answer'
      return next
    }, { timeout: 70_000, intervals: [250] }).not.toBe('wait')
    if (next === 'final') break
    if (round === 1) {
      await page.waitForTimeout(1200)
      await page.screenshot({ path: `${out}03-question.png`, ...SHOT })
      // a reaction: the first contestant to lock in buzzes in, in their question shot
      const aside = page.locator('.caption.aside')
      await aside.waitFor({ state: 'visible', timeout: 18_000 }).then(async () => {
        await page.waitForTimeout(250)
        await page.screenshot({ path: `${out}04-reaction.png`, ...SHOT })
        reaction = true
      }).catch(() => undefined)
    }
    await answers.getByRole('button').first().click()
    await expect(page.getByText('✓ Correct')).toBeVisible({ timeout: 40_000 })
    if (round === 1) {
      await page.waitForTimeout(1300) // the cheers and groans at the reveal
      await page.screenshot({ path: `${out}05-reveal.png`, ...SHOT })
    }
  }
  await expect(final).toBeVisible({ timeout: 40_000 })
  await page.waitForTimeout(2600) // the drum roll, then the winner's cheer
  await page.screenshot({ path: `${out}06-final.png`, ...SHOT })

  // the replies after each lock: every round's result, to check the lines and the logs against
  const { games } = await (await page.request.get('/api/games/quiz/games')).json() as { games: { id: string }[] }
  const finished = await (await page.request.get(`/api/games/quiz/games/${games[0]!.id}`)).json() as { rounds: Round[] }
  const explanations = finished.rounds.map((r) => r.result!.explanation)
  for (const { round, who, line } of lines) {
    const r = finished.rounds.find((x) => x.n === round)!
    const pick = r.result!.picks[who]
    const picked = pick ? r.question!.options['ABCD'.indexOf(pick)]!.toLowerCase() : null
    expect(picked && picked.length > 2 && line.toLowerCase().includes(picked), `round ${round}, ${who}: "${line}"`).toBeFalsy()
  }
  for (const file of logs.filter((f) => existsSync(f))) {
    const text = readFileSync(file, 'utf8')
    for (const e of explanations) expect(text.includes(e), `an explanation in ${file}`).toBe(false)
  }
  await page.getByRole('link', { name: 'See the leaderboard' }).click()
  await expect(page.getByRole('heading', { name: 'Quiz Showdown leaderboard' })).toBeVisible()
  await expect.poll(async () => (await board())?.games_finished, { timeout: 30_000 }).toBe((before?.games_finished ?? 0) + 1)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Quiz Showdown leaderboard' })).toBeVisible()
  await page.waitForTimeout(800)
  await page.screenshot({ path: `${out}07-leaderboard.png`, ...SHOT })

  const calls = ledgerRows().slice(callsBefore)
  const by = (a: string) => actions.filter((x) => x.action === a).map((x) => x.ms)
  writeFileSync(`${out}live_game.json`, JSON.stringify({
    start_to_first_round_s: Math.round(startSeconds * 10) / 10,
    real_calls: calls.length, cost_usd: Math.round(calls.reduce((s, c) => s + (c.cost_usd ?? 0), 0) * 1e6) / 1e6,
    unparsed: calls.filter((c) => !c.parsed).length, reaction_picture: reaction,
    action_ms: Object.fromEntries(['POST /api/games/quiz/games', 'POST /api/games/quiz/games/{id}/open',
      'POST /api/games/quiz/games/{id}/answer', 'GET /api/games/quiz/games/{id}']
      .map((a) => [a, { count: by(a).length, max: Math.max(0, ...by(a)), median: by(a).sort((x, y) => x - y)[Math.floor(by(a).length / 2)] ?? 0 }])),
    questions: finished.rounds.map((r) => ({ n: r.n, category: (r as unknown as { category: string }).category,
      text: r.question!.text, options: r.question!.options, correct: r.result!.correct, picks: r.result!.picks })),
    lines,
    leaks,
  }, null, 1))
  expect(leaks).toEqual([])
})
