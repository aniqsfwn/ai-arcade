<script setup lang="ts">
// Quiz Showdown's show over the studio: the start panel, the opening (played while the agents write the questions,
// with honest progress), the question card with its four answer buttons and the countdown, the host's and the
// contestants' lines as captions, the scoreboard, the reveal and the final scores. It is also the director: from the
// service's view and the server's clock it cuts the cameras, fills the LED screen, sets the podium displays and gives
// the cast their expressions and talking. The service decides everything that counts (when a round opens and
// closes, right and wrong, points); the page only shows it and sends the player's one answer.
import type { ApiFailure } from '~/composables/useApi'
import type { QuizStudio } from '~/quiz/studio'
import type { Letter, QuizView, RoundView } from '~/quiz/types'
import { ShowSound, type Speaker } from '~/quiz/sound'

const props = defineProps<{ studio: QuizStudio }>()
// the show's music, effects and voices; Playwright reads it through window.__quizSound
const sound = new ShowSound()
;(globalThis as unknown as { __quizSound: ShowSound }).__quizSound = sound
const soundOpen = ref(false)
const levels = ref({ ...sound.levels })
function setLevel(name: 'master' | 'music' | 'effects' | 'voice', value: number) {
  sound.setLevels({ [name]: value })
  levels.value = { ...sound.levels }
}
function setMuted(muted: boolean) {
  sound.setLevels({ muted })
  levels.value = { ...sound.levels }
}
/** Browsers start audio only after a click or a key press: the first one anywhere on the page starts it. */
function unlockSound() {
  sound.unlock()
}
let lastTick = -1
let lineCount = 0 // the spoken lines so far: a cut-off line's late end event is ignored
const { latestOpenGame, newGame, getGame, openRound, answer } = useQuiz()
const { player } = useSession()

const LETTERS: Letter[] = ['A', 'B', 'C', 'D']
const REVEAL_HOLD = 7 // seconds the reveal stays on before the next round opens
// Reads while a question is open (to see the contestants lock in, and the lock) or while the questions are being
// written: every 2 s, plus one just after the buzzer. The countdown runs on the page from the server's closing time.
// A whole game stays well under the gateway's 120 reads a minute (the show test counts them).
const POLL = 2
const AFTER_BUZZER = 0.6 // the service accepts answers until 0.5 s after the buzzer; the round locks after that
const SHOT_CYCLE = 6 // seconds on each contestant's question shot while a question is open
const LOBBY = { kind: 'title', heading: 'TONIGHT ON', title: 'QUIZ SHOWDOWN', sub: 'Five rounds · the last one counts double' } as const
/** Each contestant's shape mark and colour (never colour alone), and how the host introduces them. */
const LOOK: Record<string, { mark: string, colour: string, intro: (name: string) => string }> = {
  rookie: { mark: '▲', colour: '#ff8a3d', intro: (n) => `At podium one, a newcomer full of nerves and enthusiasm: ${n}, the Rookie!` },
  professor: { mark: '■', colour: '#4c7dff', intro: (n) => `And across the stage, a calm and brilliant mind: ${n}, the Professor!` },
  joker: { mark: '◆', colour: '#c64bff', intro: (n) => `And our wild card, never serious for long: ${n}, the Joker!` },
}
const HOLDING = [
  'Our writers are putting the finishing touches on tonight\'s questions…',
  'Every question is checked by our fact checker before it reaches this stage.',
  'Contestants, get comfortable. It\'s going to be a close one!',
]

const view = ref<QuizView | null>(null)
const offset = ref(0) // server time minus page time, corrected on every reply
const clock = ref(0) // the server's time now, as the page reckons it
const busy = ref(false)
const checking = ref(true) // looking for an open game to resume: no start panel until that is known
const failure = ref<string | null>(null)
const notice = ref<string | null>(null)
const chosen = ref<Letter | null>(null)
const caption = ref<{ who: string, text: string } | null>(null)
const aside = ref<{ who: string, text: string, colour: string } | null>(null)
const opening = ref<'idle' | 'running' | 'done'>('idle')
const revealedAt = new Map<number, number>()
let lastRead = 0
let openingRun = 0
let timer: ReturnType<typeof setInterval> | null = null
let countdownLine: ReturnType<typeof setTimeout> | null = null
let shotCycle: ReturnType<typeof setInterval> | null = null
// each contestant's next "think" while the round is open and they have not locked in
const thinking = new Map<string, ReturnType<typeof setTimeout>>()

const cast = computed(() => view.value?.contestants ?? [])
const firstName = (id: string) => (cast.value.find((c) => c.id === id)?.name ?? id).split(' ')[0]!
const look = (id: string) => LOOK[id] ?? { mark: '●', colour: '#f4f7ff', intro: (n: string) => `Welcome, ${n}!` }
const username = computed(() => player.value?.username ?? 'our challenger')

function accept(v: QuizView) {
  offset.value = v.server_now - Date.now() / 1000
  clock.value = v.server_now
  lastRead = v.server_now
  for (const r of v.rounds) if (r.phase === 'locked' && !revealedAt.has(r.n)) revealedAt.set(r.n, v.server_now)
  const fresh = v.status === 'preparing' || (v.status === 'playing' && v.rounds.every((r) => r.phase === 'ready'))
  const isNew = view.value?.id !== v.id
  view.value = v
  if (isNew) {
    if (fresh) runOpening(v)
    else opening.value = 'done'
  }
}

/** The round on show: the latest reveal while it is held, otherwise the current round; none once the game is over. */
const shown = computed<RoundView | null>(() => {
  const v = view.value
  if (!v || opening.value !== 'done') return null
  const locked = v.rounds.filter((r) => r.phase === 'locked')
  const last = locked[locked.length - 1]
  const current = v.rounds[v.current - 1]!
  const holding = last && (v.status === 'finished' || current.phase === 'ready')
    && clock.value - (revealedAt.get(last.n) ?? 0) < REVEAL_HOLD
  if (holding) return last
  return v.status === 'finished' ? null : current
})
const finished = computed(() => view.value?.status === 'finished' && opening.value === 'done' && shown.value === null)
const secondsLeft = computed(() => {
  const r = shown.value
  if (!r || r.phase !== 'answering' || r.closes_at === undefined) return 0
  return Math.max(0, Math.ceil(r.closes_at - clock.value))
})
const scoreOf = (who: string) => view.value?.scores[who] ?? { points: 0, correct: 0, wrong: 0, unanswered: 0 }
const you = computed(() => scoreOf('player'))
const winnerText = computed(() => {
  const w = view.value?.winner
  if (!w) return ''
  if (w.shared) return 'A shared win!'
  if (w.you_won) return 'You win!'
  return `${firstName(w.ids[0]!)} wins!`
})

async function act(run: () => Promise<QuizView>) {
  busy.value = true
  try {
    accept(await run())
    failure.value = null
  } catch (error) {
    failure.value = (error as ApiFailure).message ?? 'Something went wrong. Please try again.'
  } finally {
    busy.value = false
  }
}

async function tick() {
  clock.value = Date.now() / 1000 + offset.value
  const left = secondsLeft.value
  if (left > 0 && left <= 5 && left !== lastTick && shown.value?.phase === 'answering') {
    sound.setMood('countdown')
    sound.play('tick')
  }
  lastTick = left
  const v = view.value
  if (!v || busy.value || failure.value || v.status === 'finished') return
  if (v.status === 'preparing') {
    if (clock.value - lastRead >= POLL) await act(() => getGame(v.id))
    return
  }
  if (opening.value !== 'done') return
  const r = v.rounds[v.current - 1]!
  if (r.phase === 'ready') {
    if (shown.value && shown.value.n !== r.n) return // the last reveal is still on
    await act(() => openRound(v.id, r.n))
  } else if (r.phase === 'intro') {
    if (clock.value >= r.opens_at!) await act(() => getGame(v.id))
  } else if (r.phase === 'answering') {
    const lockDue = r.closes_at! + AFTER_BUZZER
    if (clock.value - lastRead >= POLL || (clock.value >= lockDue && lastRead < lockDue)) await act(() => getGame(v.id))
  }
}

async function start() {
  sound.unlock()
  sound.setMood('intro')
  chosen.value = null
  await act(() => newGame())
  if (!failure.value) revealedAt.clear()
}

const wait = (ms: number) => new Promise<void>((done) => setTimeout(done, ms))

/** The show's opening, played while the agents write the questions: the lights come up, the host turns to camera and
 * welcomes everyone, each contestant and the player are introduced on their podium displays, and the host fills the
 * time with written-in-advance lines until the questions are ready. It can be skipped. */
async function runOpening(v: QuizView) {
  const run = ++openingRun
  const s = props.studio
  const alive = () => run === openingRun && opening.value === 'running'
  opening.value = 'running'
  s.setLightLevel(0.15)
  s.setShot('host')
  s.showScreen({ kind: 'title', heading: 'LIVE TONIGHT', title: 'QUIZ SHOWDOWN', sub: 'The show is about to begin' })
  s.host.turnTo(s.contestant.headPosition(), 0) // facing her contestants as the lights come up...
  await wait(500)
  if (!alive()) return
  s.setLightLevel(1, 2.5)
  s.host.turnTo(s.camera.position, 1.1) // ...then to camera
  await wait(1200)
  if (!alive()) return
  say('host', 'Good evening, and welcome to Quiz Showdown! I\'m Vivi Volt.', 'happy')
  s.host.perform('welcome')
  await wait(3800)
  if (!alive()) return
  say('host', `Tonight: ${v.rounds_total} questions, twenty seconds each, and the last one counts double!`, 'happy')
  await wait(3800)
  if (!alive()) return
  s.setShot('wide')
  say('host', 'Let\'s meet tonight\'s contestants!', 'excited')
  await wait(2400)
  for (const c of v.contestants) {
    if (!alive()) return
    s.setShot(s.contestants[c.id] ? `question:${c.id}` : 'wide') // the Joker has no character on stage yet
    s.setPodium(c.id, { highlight: true })
    sound.play('podium')
    s.contestants[c.id]?.express('excited')
    s.host.perform('present', { towards: s.contestants[c.id]?.headPosition(), hold: 2.2 })
    setTimeout(() => { if (alive()) s.contestants[c.id]?.perform('cheer') }, 700)
    say('host', look(c.id).intro(c.name), 'happy')
    await wait(3400)
    s.setPodium(c.id, { highlight: false })
    s.contestants[c.id]?.express('neutral')
  }
  if (!alive()) return
  s.setShot('wide')
  s.setPodium('player', { highlight: true, name: username.value })
  sound.play('podium')
  say('host', `And tonight's challenger, at the front: ${username.value}!`, 'excited')
  s.host.perform('present', { towards: s.playerPodium, hold: 1.8 })
  await wait(3000)
  s.setPodium('player', { highlight: false })
  s.host.turnTo(s.contestant.headPosition(), 1.0)
  for (let k = 0; alive() && view.value?.status === 'preparing'; k++) {
    say('host', HOLDING[k % HOLDING.length], 'happy')
    await wait(4200)
  }
  if (alive()) opening.value = 'done'
}

function skipOpening() {
  openingRun++
  opening.value = 'done'
  props.studio.setLightLevel(1)
  props.studio.setPodium('player', { highlight: false, name: username.value })
  for (const c of cast.value) props.studio.setPodium(c.id, { highlight: false })
}

async function pick(letter: Letter) {
  const v = view.value
  const r = shown.value
  if (!v || !r || r.phase !== 'answering' || r.you || busy.value || chosen.value) return
  chosen.value = letter
  notice.value = null
  sound.play('select')
  const nonce = crypto.randomUUID().replaceAll('-', '') // the same nonce on a resend, so it counts once
  busy.value = true
  try {
    for (let attempt = 0; ; attempt++) {
      try {
        accept(await answer(v.id, r.n, letter, nonce))
        sound.play('submit')
        break
      } catch (error) {
        const f = error as ApiFailure
        if (attempt === 0 && (f.status === 0 || f.status >= 502)) continue
        throw f
      }
    }
  } catch (error) {
    notice.value = (error as ApiFailure).message
    chosen.value = null
  } finally {
    busy.value = false
  }
}

function onKey(event: KeyboardEvent) {
  const letter = event.key.toUpperCase() as Letter
  if (LETTERS.includes(letter) && !event.ctrlKey && !event.metaKey && !event.altKey) pick(letter)
}

function say(who: string, text: string | undefined | null, expression = 'happy') {
  if (!text) return
  if (who === 'host') {
    caption.value = { who: 'Vivi Volt', text }
    const seconds = Math.min(6, 0.8 + text.length * 0.045)
    props.studio.host.talkFor(seconds, expression)
    // the mouth stops with the voice, and the listeners blink (and now and then nod) at the end of her sentence
    const mine = ++lineCount // a newer line cuts this one off (its end event arrives late): only the latest counts
    const ended = () => {
      if (mine !== lineCount) return
      props.studio.host.stopTalking()
      for (const c of cast.value) props.studio.contestants[c.id]?.listen()
    }
    const line = sound.say('host', text)
    if (line) line.onend = ended
    else setTimeout(ended, seconds * 1000)
  } else {
    aside.value = { who: firstName(who), text, colour: look(who).colour }
    props.studio.contestants[who]?.talkFor(Math.min(4, 0.6 + text.length * 0.05), expression)
    const mine = ++lineCount
    const line = sound.say(who as Speaker, text)
    if (line) line.onend = () => { if (mine === lineCount) props.studio.contestants[who]?.stopTalking() }
  }
}

const beat = computed(() => {
  if (!view.value) return 'lobby'
  if (opening.value !== 'done') return 'opening'
  if (finished.value) return 'final'
  return shown.value ? `${shown.value.n}:${shown.value.phase}` : 'lobby'
})

function stopShotCycle() {
  if (shotCycle) clearInterval(shotCycle)
  shotCycle = null
  for (const t of thinking.values()) clearTimeout(t)
  thinking.clear()
}

/** While the round is open, a contestant who has not locked in thinks: looks up and aside for 1.2 to 2.6 s, every few
 * seconds, until they lock in (then they buzz in). */
function thinkUntilLocked(id: string, first: number) {
  thinking.set(id, setTimeout(() => {
    const r = shown.value
    if (!r || r.phase !== 'answering' || r.contestants?.[id]?.submitted) return
    const hold = 1.2 + Math.random() * 1.4
    props.studio.contestants[id]?.perform('think', { hold })
    thinkUntilLocked(id, (hold + 1.3 + Math.random() * 1.8) * 1000)
  }, first))
}

/** Where the player's console starts on screen in the wide shot (CSS pixels from the left), so the reveal strip
 * and the final panel sit beside it as a lower third and leave every podium display in view; null: centre them. */
const consoleLeft = ref<number | null>(null)
function placeBesideConsole() {
  const rect = props.studio.displayRects().player
  consoleLeft.value = rect && rect.left > 300 ? Math.floor(rect.left) : null
}

/** The show beat changed: cut, fill the screen, cue the cast. */
function stage(now: string) {
  const s = props.studio
  const v = view.value
  const r = shown.value
  if (countdownLine) clearTimeout(countdownLine)
  stopShotCycle()
  if (now === 'opening') {
    sound.setMood('intro')
    return
  }
  if (now === 'lobby' || !v) {
    sound.setMood('off')
    s.setShot('wide')
    s.showScreen(LOBBY)
    for (const id of s.cast) s.setPodium(id, { score: 0, highlight: false })
    s.setPodium('player', { score: 0, name: username.value })
    return
  }
  s.setPodium('player', { score: you.value.points, name: username.value })
  if (now === 'final') {
    s.setShot('wide')
    placeBesideConsole()
    const won = !!v.winner?.you_won
    sound.setMood('reveal')
    sound.play('announce') // the drum roll, then the result
    setTimeout(() => {
      sound.play(won ? 'victory' : 'defeat')
      sound.play(won ? 'applause' : 'aww')
      sound.setMood('final')
    }, 1500)
    const winner = v.winner!
    const totals = [`YOU ${you.value.points}`, ...cast.value.map((c) => `${firstName(c.id).toUpperCase()} ${scoreOf(c.id).points}`)]
    s.showScreen({ kind: 'title', heading: 'FINAL SCORES', title: totals.join(' · '),
      sub: winner.shared ? 'A shared win!' : winner.you_won ? 'You are the champion!' : `${firstName(winner.ids[0]!)} takes the crown!` })
    say('host', v.closing, 'excited')
    for (const c of cast.value) s.contestants[c.id]?.express(winner.ids.includes(c.id) ? 'excited' : 'sad')
    // with the result's sting, after the drum roll: the winners cheer and hold it, the others groan
    setTimeout(() => {
      for (const c of cast.value) s.contestants[c.id]?.perform(winner.ids.includes(c.id) ? 'cheer' : 'groan', { hold: 2.4 })
      s.host.perform('welcome', { hold: 2 })
    }, 1500)
    aside.value = null
    return
  }
  if (!r) return
  const heading = `ROUND ${r.n} OF ${v.rounds_total} · ${r.category?.toUpperCase()}${r.final ? ' · DOUBLE POINTS' : ''}`
  if (r.phase === 'intro') {
    chosen.value = null
    aside.value = null
    sound.setMood('scores')
    if (r.final) sound.play('announce')
    s.setShot('wide')
    s.showScreen({ kind: 'title', heading: `ROUND ${r.n} OF ${v.rounds_total}`, title: (r.category ?? '').toUpperCase(),
      sub: r.final ? 'Final Showdown · double points' : undefined })
    say('host', r.host?.intro, 'happy')
    for (const c of cast.value) s.contestants[c.id]?.express(r.final ? 'nervous' : 'curious')
  } else if (r.phase === 'answering') {
    sound.setMood('question')
    const ids = cast.value.map((c) => c.id).filter((id) => s.contestants[id]) // only those with a character on stage
    let i = 0
    s.setShot(`question:${ids[0]}`)
    if (ids.length > 1) {
      shotCycle = setInterval(() => s.setShot(`question:${ids[++i % ids.length]}`), SHOT_CYCLE * 1000)
    }
    s.showScreen({ kind: 'question', heading, question: r.question!.text, answers: r.question!.options })
    say('host', r.host?.question, 'neutral')
    for (const c of cast.value) {
      s.contestants[c.id]?.express('thinking')
      if (s.contestants[c.id]) s.contestants[c.id]!.reading = true // fewer blinks while reading the question
      thinkUntilLocked(c.id, 300 + Math.random() * 1200)
    }
    s.host.perform('present', { towards: s.screenCentre, hold: 1.6 })
    countdownLine = setTimeout(() => say('host', r.host?.countdown, 'happy'), 4500)
  } else if (r.phase === 'locked') {
    s.setShot('wide')
    placeBesideConsole()
    for (const c of cast.value) if (s.contestants[c.id]) s.contestants[c.id]!.reading = false
    const mine = r.result!.outcome.player
    sound.setMood('reveal')
    if (mine === 'unanswered') sound.play('timeUp')
    setTimeout(() => {
      sound.play(mine === 'right' ? 'correct' : 'wrong')
      sound.play(mine === 'right' ? 'applause' : 'aww')
    }, mine === 'unanswered' ? 700 : 150)
    if ((r.result!.points.player ?? 0) > 0) setTimeout(() => sound.play('score'), 1100)
    setTimeout(() => { if (shown.value?.n === r.n && shown.value.phase === 'locked') sound.setMood('scores') }, 2600)
    s.showScreen({ kind: 'question', heading, question: r.question!.text, answers: r.question!.options,
      correct: r.result!.correct })
    say('host', r.host?.reveal, 'happy')
    for (const c of cast.value) {
      const outcome = r.result!.outcome[c.id]
      s.contestants[c.id]?.express(outcome === 'right' ? 'excited' : outcome === 'wrong' ? 'sad' : 'nervous')
      setTimeout(() => s.contestants[c.id]?.perform(outcome === 'right' ? 'cheer' : 'groan'), 350 + Math.random() * 300)
      s.setPodium(c.id, { score: scoreOf(c.id).points })
    }
  }
}

watch(beat, (now) => stage(now))
// each contestant's lock-in line, when they lock in; also when their locking in is what closed the round (then it
// comes with the reveal), so it is never lost
watch(() => shown.value?.contestants ? JSON.stringify(Object.entries(shown.value.contestants).map(([id, c]) => [id, c.submitted])) : '',
  (now, before) => {
    const r = shown.value
    if (!r?.contestants || !(r.phase === 'answering' || r.phase === 'locked')) return
    const was = Object.fromEntries(before ? JSON.parse(before) as [string, boolean][] : [])
    for (const [id, c] of Object.entries(r.contestants)) {
      if (c.submitted && !was[id]) {
        const t = thinking.get(id)
        if (t) clearTimeout(t)
        thinking.delete(id)
        if (props.studio.contestants[id]) props.studio.contestants[id]!.reading = false
        if (r.phase === 'answering') {
          props.studio.contestants[id]?.perform('buzz')
          sound.play('podium')
        }
        if (c.line) say(id, c.line, 'happy')
      }
    }
  })

/** "B, right (+100)", "C, wrong" or "no answer", for the reveal strip. */
function answerText(r: RoundView, who: string): string {
  const pick = r.result?.picks[who]
  const outcome = r.result?.outcome[who]
  if (!pick || outcome === 'unanswered') return 'no answer'
  return outcome === 'right' ? `${pick}, right (+${r.result!.points[who]})` : `${pick}, wrong`
}

/** The marks on an answer button: Correct, Your answer, and each contestant who picked it (after the reveal). */
function optionState(r: RoundView, letter: Letter): string[] {
  const marks: string[] = []
  if (r.phase !== 'locked' || !r.result) {
    if (r.you?.option === letter || chosen.value === letter) marks.push('Your answer')
    return marks
  }
  if (r.result.correct === letter) marks.push('Correct')
  if (r.result.picks.player === letter) marks.push('Your answer')
  for (const c of cast.value) if (r.result.picks[c.id] === letter) marks.push(c.id)
  return marks
}

function markLabel(r: RoundView, letter: Letter, m: string): string {
  if (m === 'Correct') return '✓ Correct'
  if (m === 'Your answer') return r.phase === 'locked' && !optionState(r, letter).includes('Correct') ? '✕ Your answer' : '★ Your answer'
  return `${look(m).mark} ${firstName(m)}`
}

function onResize() {
  if (consoleLeft.value !== null) requestAnimationFrame(placeBesideConsole) // after the page has resized the canvas
}

onMounted(async () => {
  window.addEventListener('keydown', onKey)
  window.addEventListener('resize', onResize)
  window.addEventListener('pointerdown', unlockSound)
  window.addEventListener('keydown', unlockSound)
  stage('lobby')
  timer = setInterval(tick, 250)
  try {
    const open = await latestOpenGame()
    if (open) accept(open)
  } catch {
    // no saved game to resume: the start panel shows
  } finally {
    checking.value = false
  }
})

onBeforeUnmount(() => {
  openingRun++
  window.removeEventListener('keydown', onKey)
  window.removeEventListener('resize', onResize)
  window.removeEventListener('pointerdown', unlockSound)
  window.removeEventListener('keydown', unlockSound)
  sound.dispose()
  if (timer) clearInterval(timer)
  if (countdownLine) clearTimeout(countdownLine)
  stopShotCycle()
})
</script>

<template>
  <div class="show" :class="{ 'beside-console': consoleLeft !== null }" :style="consoleLeft !== null ? { '--console-left': `${consoleLeft}px` } : undefined">
    <!-- scoreboard -->
    <div v-if="view" class="scoreboard" aria-label="Scores">
      <span class="round" v-if="shown">Round {{ shown.n }} of {{ view.rounds_total }}</span>
      <span class="entry you"><span aria-hidden="true">★</span> You <strong>{{ you.points }}</strong></span>
      <span v-for="c in cast" :key="c.id" class="entry" :style="{ color: look(c.id).colour }">
        <span aria-hidden="true">{{ look(c.id).mark }}</span> {{ firstName(c.id) }} <strong>{{ scoreOf(c.id).points }}</strong></span>
    </div>

    <!-- captions: what the host and the contestants say -->
    <div class="captions" aria-live="polite">
      <p v-if="caption" class="caption"><span class="who">{{ caption.who }}</span> {{ caption.text }}</p>
      <p v-if="aside" class="caption aside" :style="{ borderLeftColor: aside.colour }">
        <span class="who" :style="{ color: aside.colour }">{{ aside.who }}</span> {{ aside.text }}</p>
    </div>

    <!-- start -->
    <p v-if="checking && !view" class="panel" role="status">Finding your seat…</p>
    <section v-else-if="!view" class="panel start" aria-labelledby="quiz-start-title">
      <h2 id="quiz-start-title">Tonight on Quiz Showdown</h2>
      <p>Five questions against tonight's contestants. You have 20 seconds for each, one answer each time. The last
        round counts double.</p>
      <p v-if="failure" class="notice bad" role="alert">{{ failure }}</p>
      <button class="button" type="button" :disabled="busy" @click="start">Start the show</button>
    </section>

    <!-- the opening, while the questions are written: honest progress, and a way past it -->
    <section v-else-if="opening !== 'done' || view.status === 'preparing'" class="panel opening" aria-labelledby="quiz-opening-title">
      <h2 id="quiz-opening-title" class="visually-hidden">The opening</h2>
      <p class="progress-label" role="status">{{ view.status === 'preparing'
        ? `Writing tonight's questions… ${view.prepared} of ${view.rounds_total} ready`
        : 'Tonight\'s questions are ready.' }}</p>
      <div class="bar" role="progressbar" aria-label="Questions ready" :aria-valuenow="view.prepared" aria-valuemin="0"
        :aria-valuemax="view.rounds_total"><span :style="{ width: `${(100 * view.prepared) / view.rounds_total}%` }" /></div>
      <p v-if="failure" class="notice bad" role="alert">{{ failure }}</p>
      <button v-if="opening !== 'done'" class="button quiet" type="button" @click="skipOpening">Skip the opening</button>
    </section>

    <!-- final -->
    <section v-else-if="finished && view.winner" class="panel final" aria-labelledby="quiz-final-title">
      <h2 id="quiz-final-title">{{ winnerText }}</h2>
      <p class="totals">You <strong>{{ you.points }}</strong> ({{ you.correct }} right)<template v-for="c in cast" :key="c.id">
        · {{ firstName(c.id) }} <strong>{{ scoreOf(c.id).points }}</strong> ({{ scoreOf(c.id).correct }} right)</template></p>
      <p v-if="failure" class="notice bad" role="alert">{{ failure }}</p>
      <div class="actions">
        <button class="button" type="button" :disabled="busy" @click="start">Play again</button>
        <NuxtLink class="button quiet" to="/games/quiz/leaderboard">See the leaderboard</NuxtLink>
      </div>
    </section>

    <!-- the reveal: a compact strip low on the screen; the LED wall and the podiums carry the rest -->
    <section v-else-if="shown && shown.phase === 'locked' && shown.result && shown.question" class="strip"
      :aria-label="`Round ${shown.n} result`">
      <p class="strip-line">
        <span class="mark ok">✓ Correct</span>
        <strong>{{ shown.result.correct }} · {{ shown.question.options[LETTERS.indexOf(shown.result.correct)] }}</strong>
        <span class="who-said" :class="shown.result.outcome.player">★ Your answer: {{ answerText(shown, 'player') }}</span>
        <span v-for="c in cast" :key="c.id" class="who-said" :class="shown.result.outcome[c.id]">
          {{ look(c.id).mark }} {{ firstName(c.id) }}: {{ answerText(shown, c.id) }}</span>
      </p>
      <p class="explanation">{{ shown.result.explanation }}</p>
    </section>

    <!-- the question card -->
    <section v-else-if="shown && shown.phase !== 'ready'" class="card" :aria-label="`Round ${shown.n}`">
      <header class="card-head">
        <span class="category">{{ shown.category }}</span>
        <span v-if="shown.final" class="double">Final Showdown · double points</span>
        <span v-if="shown.phase === 'answering'" class="timer" role="timer" :aria-label="`${secondsLeft} seconds left`">
          <svg viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="17" class="track" />
            <circle cx="20" cy="20" r="17" class="ring" :style="{ strokeDashoffset: `${106.8 * (1 - secondsLeft / (view.round_seconds || 20))}` }" /></svg>
          <span class="seconds">{{ secondsLeft }}</span>
        </span>
      </header>
      <p v-if="shown.phase === 'intro'" class="question waiting">Get ready…</p>
      <template v-else-if="shown.question">
        <h2 class="question">{{ shown.question.text }}</h2>
        <div class="answers" role="group" aria-label="Answers">
          <button v-for="(text, i) in shown.question.options" :key="i" type="button" class="answer"
            :class="{ picked: optionState(shown, LETTERS[i]!).includes('Your answer'),
                      right: optionState(shown, LETTERS[i]!).includes('Correct'),
                      wrong: shown.phase === 'locked' && optionState(shown, LETTERS[i]!).includes('Your answer') && !optionState(shown, LETTERS[i]!).includes('Correct') }"
            :disabled="shown.phase !== 'answering' || !!shown.you || !!chosen || busy"
            :aria-pressed="optionState(shown, LETTERS[i]!).includes('Your answer')"
            @click="pick(LETTERS[i]!)">
            <span class="letter">{{ LETTERS[i] }}</span>
            <span class="text">{{ text }}</span>
            <span class="marks">
              <span v-for="m in optionState(shown, LETTERS[i]!)" :key="m" class="mark"
                :class="m === 'Correct' ? 'ok' : m === 'Your answer' ? 'mine' : 'them'"
                :style="m !== 'Correct' && m !== 'Your answer' ? { background: look(m).colour } : undefined">
                {{ markLabel(shown, LETTERS[i]!, m) }}
              </span>
            </span>
          </button>
        </div>
        <p v-if="shown.phase === 'answering' && (shown.you || chosen)" class="status">Locked in. Waiting for the buzzer…</p>
        <p v-if="shown.phase === 'locked' && shown.result" class="explanation">{{ shown.result.explanation }}</p>
        <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      </template>
      <p v-if="failure" class="notice bad" role="alert">{{ failure }}
        <button class="button quiet" type="button" @click="failure = null">Try again</button></p>
    </section>
    <!-- sound: master, music, effects and voices, and mute -->
    <div class="sound">
      <button class="button quiet" type="button" :aria-expanded="soundOpen" aria-controls="quiz-sound"
        @click="soundOpen = !soundOpen">{{ levels.muted ? 'Sound off' : 'Sound' }}</button>
      <div v-if="soundOpen" id="quiz-sound" class="sound-panel" role="group" aria-label="Sound">
        <label v-for="name in (['master', 'music', 'effects', 'voice'] as const)" :key="name">
          <span>{{ { master: 'Master', music: 'Music', effects: 'Effects', voice: 'Voices' }[name] }}</span>
          <input type="range" min="0" max="1" step="0.05" :value="levels[name]"
            @input="setLevel(name, Number(($event.target as HTMLInputElement).value))">
        </label>
        <label class="mute"><input type="checkbox" :checked="levels.muted"
          @change="setMuted(($event.target as HTMLInputElement).checked)"> Mute</label>
      </div>
    </div>
  </div>
</template>

<style scoped>
.show {
  position: absolute;
  inset: 0;
  pointer-events: none;
  font-family: var(--text);
  color: #f4f7ff;
}

.show > * {
  pointer-events: auto;
}

.scoreboard {
  position: absolute;
  top: 1rem;
  right: 1rem;
  display: flex;
  gap: 1rem;
  align-items: center;
  padding: 0.5rem 0.9rem;
  background: rgba(18, 11, 46, 0.78);
  border: 1px solid rgba(45, 226, 255, 0.35);
  border-radius: 8px;
  font-size: 1.05rem;
}

.scoreboard strong {
  font-family: var(--display);
  font-size: 1.5rem;
  margin-left: 0.25rem;
}

.scoreboard .you { color: #ffc23d; }
.scoreboard .round { opacity: 0.8; }

.captions {
  position: absolute;
  left: 1rem;
  top: 1rem;
  max-width: min(46rem, 55vw);
  display: grid;
  gap: 0.4rem;
  pointer-events: none;
}

.caption {
  margin: 0;
  padding: 0.5rem 0.8rem;
  background: rgba(18, 11, 46, 0.8);
  border-left: 4px solid #2de2ff;
  border-radius: 4px;
  font-size: 1.1rem;
  line-height: 1.35;
}

.caption.aside { border-left-color: #ff8a3d; }

.who {
  font-family: var(--display);
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  margin-right: 0.4rem;
  color: #2de2ff;
}

.caption.aside .who { color: #ff8a3d; }

.panel {
  position: absolute;
  left: 50%;
  bottom: 2rem;
  transform: translateX(-50%);
  width: min(40rem, 92vw);
  padding: 1.25rem 1.5rem;
  background: rgba(18, 11, 46, 0.9);
  border: 1px solid rgba(45, 226, 255, 0.4);
  border-radius: 10px;
}

.panel h2 {
  font-family: var(--display);
  font-size: 2rem;
  margin: 0 0 0.5rem;
}

.card {
  position: absolute;
  left: 50%;
  bottom: 1.25rem;
  transform: translateX(-50%);
  width: min(70rem, 94vw);
  padding: 1rem 1.25rem 1.1rem;
  background: rgba(18, 11, 46, 0.9);
  border: 1px solid rgba(45, 226, 255, 0.45);
  border-radius: 12px;
}

.card-head {
  display: flex;
  align-items: center;
  gap: 1rem;
  font-family: var(--display);
  font-weight: 800;
  font-style: italic;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #2de2ff;
}

.double { color: #ffc23d; }

.timer {
  margin-left: auto;
  position: relative;
  width: 3rem;
  height: 3rem;
  display: grid;
  place-items: center;
}

.timer svg {
  position: absolute;
  inset: 0;
  transform: rotate(-90deg);
}

.timer circle {
  fill: none;
  stroke-width: 4;
}

.timer .track { stroke: rgba(244, 247, 255, 0.15); }
.timer .ring { stroke: #2de2ff; stroke-dasharray: 106.8; transition: stroke-dashoffset 0.25s linear; }

.seconds {
  font-size: 1.3rem;
  font-style: normal;
  color: #f4f7ff;
}

.question {
  font-family: var(--text);
  font-size: clamp(1.3rem, 2.1vw, 1.9rem);
  font-weight: 700;
  margin: 0.5rem 0 0.8rem;
  line-height: 1.25;
}

.waiting { opacity: 0.8; }

.answers {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.6rem;
}

.answer {
  display: flex;
  align-items: center;
  gap: 0.8rem;
  min-height: 3.4rem;
  padding: 0.5rem 0.9rem;
  font: inherit;
  font-size: 1.2rem;
  text-align: left;
  color: #f4f7ff;
  background: rgba(244, 247, 255, 0.07);
  border: 2px solid #3a3656;
  border-radius: 8px;
  cursor: pointer;
}

.answer:hover:not(:disabled),
.answer:focus-visible {
  border-color: #2de2ff;
  outline: none;
}

.answer:disabled { cursor: default; }
.answer.picked { border-color: #ffc23d; background: rgba(255, 194, 61, 0.14); }
.answer.right { border-color: #3dffa8; background: rgba(61, 255, 168, 0.16); }
.answer.wrong { border-color: #ff5a5a; background: rgba(255, 90, 90, 0.14); }

.letter {
  font-family: var(--display);
  font-weight: 800;
  font-size: 1.5rem;
  color: #ffc23d;
  min-width: 1.2rem;
}

.text { flex: 1; }

.marks {
  display: flex;
  gap: 0.4rem;
}

.mark {
  font-size: 0.85rem;
  font-weight: 700;
  padding: 0.15rem 0.45rem;
  border-radius: 4px;
  white-space: nowrap;
}

.mark.ok { background: #3dffa8; color: #0c0820; }
.mark.mine { background: #ffc23d; color: #0c0820; }
.mark.them { color: #0c0820; }

.status,
.explanation {
  margin: 0.7rem 0 0;
  font-size: 1.05rem;
}

.explanation { color: #d8dcf0; }

.opening .progress-label {
  margin: 0 0 0.5rem;
  font-size: 1.1rem;
}

.bar {
  height: 0.5rem;
  margin-bottom: 0.8rem;
  background: rgba(244, 247, 255, 0.12);
  border-radius: 999px;
  overflow: hidden;
}

.bar span {
  display: block;
  height: 100%;
  background: #2de2ff;
  transition: width 0.4s ease-out;
}

.actions {
  display: flex;
  gap: 0.75rem;
  align-items: center;
}

.strip {
  position: absolute;
  left: 50%;
  bottom: 1rem;
  transform: translateX(-50%);
  width: min(62rem, 94vw);
  padding: 0.55rem 1rem 0.6rem;
  background: rgba(18, 11, 46, 0.88);
  border: 1px solid rgba(61, 255, 168, 0.5);
  border-radius: 10px;
}

.strip-line {
  margin: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem 1rem;
  font-size: 1.15rem;
}

.strip-line strong {
  font-size: 1.3rem;
}

.who-said.right { color: #3dffa8; }
.who-said.wrong { color: #ff8f8f; }
.who-said.unanswered { color: #c9cde0; }

.sound {
  position: absolute;
  right: 1rem;
  top: 4.6rem; /* under the scoreboard, clear of the question card and the lower third */
  display: grid;
  justify-items: end;
  gap: 0.5rem;
}

.sound-panel {
  display: grid;
  gap: 0.45rem;
  padding: 0.75rem 0.9rem;
  background: rgba(18, 11, 46, 0.92);
  border: 1px solid rgba(45, 226, 255, 0.4);
  border-radius: 10px;
}

.sound-panel label {
  display: grid;
  grid-template-columns: 5rem 9rem;
  align-items: center;
  gap: 0.6rem;
}

.sound-panel .mute {
  display: flex;
}

/* at the reveal and the final screen: a lower third on the left, ending before the player's console, so no podium
   display is covered (the wide shot shows the contestants' displays higher up, the console at the bottom centre) */
.show.beside-console .strip,
.show.beside-console .final {
  left: 1rem;
  bottom: 1rem;
  transform: none;
  width: min(62rem, calc(var(--console-left) - 2rem));
}

.show.beside-console .final {
  width: min(40rem, calc(var(--console-left) - 2rem));
}

.strip .explanation {
  margin: 0.35rem 0 0;
  font-size: 1rem;
}
</style>
