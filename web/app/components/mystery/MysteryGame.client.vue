<script setup lang="ts">
// The 3D game surface: canvas plus the light HUD, inspect panel and pause menu drawn over it.
import type { GameBridge, GameView, Tone } from '~/game/types'
import type { FrameCap, GameSettings, Quality } from '~/game/settings'
import { loadSettings, saveSettings } from '~/game/settings'

const props = defineProps<{ view: GameView; bridge: GameBridge }>()
const emit = defineEmits<{ game: [view: GameView]; newCase: [] }>()

const canvas = ref<HTMLCanvasElement | null>(null)
const loading = ref({ progress: 0, label: 'Opening Hale House' })
const ready = ref(false)
const active = ref(false)
const prompt = ref<string | null>(null)
const inspecting = ref<{ title: string; text: string } | null>(null)
const messages = ref<{ id: number; kind: string; title?: string; text: string }[]>([])
const stats = ref<{ fps: number; drawCalls: number; room: string; target: string; position: string; scale: number } | null>(null)
const failed = ref('')
const settings = ref<GameSettings>(loadSettings())
const menu = ref<'pause' | 'settings' | 'controls'>('pause')
const qualityChanged = ref(false)
const conversation = ref<{ id: string; name: string; suspect: boolean } | null>(null)
const question = ref('')
const asked = ref('')
const reply = ref('')
const asking = ref(false)
const talkError = ref('')
const questionInput = ref<HTMLInputElement | null>(null)
const saidBox = ref<HTMLElement | null>(null)
const cards = ref<{ key: number; id: string; title: string; text: string; source: string }[]>([])
const journalOpen = ref(false)
const examining = ref(false)
const shown = ref('')
const closed = computed(() => props.view.status === 'solved' || props.view.status === 'unsolved')
// He or she, for the person being questioned (from the case data).
const FORMS = { he: { He: 'He', him: 'him', his: 'his' }, she: { He: 'She', him: 'her', his: 'her' } } as const
const talkWords = computed(() => FORMS[props.view.suspects.find((s) => s.id === conversation.value?.id)?.pronoun ?? 'he'])
// What to do next, from what has been found so far (never from the solution).
const objective = computed(() => {
  const fromBody = props.view.clues.filter((c) => c.source === 'the body').length
  if (fromBody === 0) {
    return props.view.murder_room === 'study'
      ? `${props.view.victim.name} lies in the study, through the door in the library's east wall. Examine the body.`
      : `${props.view.victim.name} lies by the east shelves. Examine the body.`
  }
  if (fromBody < 3) return 'Examine the body more closely.'
  if (!props.view.clues.some((c) => c.kind === 'forensic')) return 'Search the room, and read the case files in your journal.'
  return 'Weigh the evidence. When you are sure, accuse from your journal.'
})
let cardKey = 0
let runtime: import('~/game/runtime').MansionRuntime | null = null
let messageId = 0

function addMessage(message: { kind: string; title?: string; text: string }) {
  const id = ++messageId
  messages.value = [...messages.value.slice(-2), { id, ...message }]
  setTimeout(() => { messages.value = messages.value.filter((m) => m.id !== id) }, message.kind === 'clue' ? 9000 : 6500)
}

onMounted(async () => {
  try {
    const { MansionRuntime } = await import('~/game/runtime')
    runtime = new MansionRuntime(canvas.value!, settings.value, props.bridge, {
      loading: (progress, label) => { loading.value = { progress, label } },
      prompt: (text) => { prompt.value = text },
      message: addMessage,
      inspect: (item) => { inspecting.value = item },
      game: (view) => emit('game', view),
      stats: (s) => { stats.value = s },
      examining: (on) => { examining.value = on },
      clues: (found) => {
        // Each new piece of evidence gets a card for a while; all of it is kept in the journal.
        for (const card of found) {
          const key = ++cardKey
          cards.value = [...cards.value.slice(-2), { key, ...card }]
          setTimeout(() => { cards.value = cards.value.filter((c) => c.key !== key) }, 12000)
        }
      },
      converse: (person) => {
        conversation.value = person
        question.value = ''
        asked.value = ''
        reply.value = ''
        talkError.value = ''
        // Focus after the key that opened the conversation has finished, so the E is not typed into the box.
        if (person) setTimeout(() => questionInput.value?.focus(), 60)
      },
    }, props.view)
    await runtime.start()
    ready.value = true
    if (new URLSearchParams(location.search).has('playtest')) (window as any).__mm = runtime
  } catch (error) {
    failed.value = 'The house could not be opened in this browser. Try reloading, or choose Low quality in settings.'
    console.error(error)
  }
  document.addEventListener('pointerlockchange', onPointerLock)
})

onBeforeUnmount(() => {
  document.removeEventListener('pointerlockchange', onPointerLock)
  runtime?.dispose()
  runtime = null
})

watch(() => props.view, (view) => runtime?.setView(view))

function onPointerLock() {
  // Leaving pointer lock (Esc) pauses, unless the player is turning an object over.
  if (!document.pointerLockElement && active.value && !inspecting.value && !conversation.value && !journalOpen.value) pause()
}

async function enter() {
  if (!runtime) return
  menu.value = 'pause'
  active.value = true
  await runtime.activate()
}

function pause() {
  active.value = false
  runtime?.pause()
}

function openJournal() {
  journalOpen.value = true
  runtime?.setOverlay(true)
}

function closeJournal() {
  journalOpen.value = false
  runtime?.setOverlay(false)
}

function onKey(e: KeyboardEvent) {
  if (e.code === 'KeyJ' && ready.value && active.value && !conversation.value && !inspecting.value && !journalOpen.value && !closed.value) {
    e.preventDefault()
    openJournal()
    return
  }
  if (e.code === 'Escape') {
    if (journalOpen.value) {
      closeJournal()
    } else if (conversation.value) {
      leaveConversation()
    } else if (inspecting.value) {
      runtime?.endInspect()
    } else if (active.value) {
      pause()
    }
  }
}
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))

// Lines for a member of staff who is not one of tonight's suspects: polite, but they send the detective to the guests.
const BYSTANDER_LINES: Record<string, string[]> = {
  graves: [
    'I was below stairs with the rest of the staff all evening, Detective. The guests are the ones you will want to speak to.',
    'The storm has the roads under water until dawn. Nobody has left this house tonight, I can promise you that.',
    'I keep the house, Detective, not its secrets. You will find the guests more talkative than I am.',
  ],
  ada: [
    'I was below stairs at my work the whole evening, sir. I never went near the family rooms.',
    'I only do the grates and the trays, sir. You would want to ask the guests, not me.',
    "Please, sir, I don't know anything. Mr Graves will tell you I keep to my work.",
  ],
  vivienne: [
    'I was singing for the company most of the evening, Detective. Half the house heard me; ask any of them.',
    'I am a guest here, nothing more. The family keeps its quarrels behind closed doors, and I keep out of them.',
    'You may have one more question, Detective, and then I should like to sit down. It has been a long night.',
  ],
}
let bystanderLine = 0

/** What a person said that the case recorded (their account, or what they held back) becomes a card, as finds do. */
function cardsFor(newClues: string[] | undefined, game: GameView) {
  for (const id of newClues ?? []) {
    const clue = game.clues.find((c) => c.id === id)
    if (!clue) continue
    const key = ++cardKey
    cards.value = [...cards.value.slice(-2), { key, id: clue.id, title: clue.title, text: clue.text, source: clue.source }]
    setTimeout(() => { cards.value = cards.value.filter((c) => c.key !== key) }, 12000)
  }
}

function speak(text: string) {
  reply.value += text
  for (const word of text.split(/\s+/)) if (word) runtime?.speakWord(word)
}

// The reply box is short (the panel keeps to the lower third): follow the words as they arrive.
watch(reply, () => nextTick(() => { if (saidBox.value) saidBox.value.scrollTop = saidBox.value.scrollHeight }))

async function askQuestion(tone: Tone) {
  const person = conversation.value
  const text = question.value.trim()
  if (!person || !text || asking.value) return
  asked.value = text
  question.value = ''
  reply.value = ''
  talkError.value = ''
  asking.value = true
  try {
    if (!person.suspect) {
      // Scripted, so it costs no question and no model call; paced so the lips keep up with the subtitle.
      const lines = BYSTANDER_LINES[person.id] ?? BYSTANDER_LINES.graves!
      const words = lines[bystanderLine++ % lines.length]!.split(' ')
      for (const word of words) {
        if (conversation.value !== person) return
        speak(`${reply.value ? ' ' : ''}${word}`)
        await new Promise((resolve) => setTimeout(resolve, 260))
      }
      return
    }
    const answer = await props.bridge.ask(person.id, text, speak, tone)
    if ('reply' in answer.result && answer.result.reply) reply.value = answer.result.reply
    emit('game', answer.game)
    cardsFor((answer.result as { new_clues?: string[] }).new_clues, answer.game)
  } catch (error) {
    talkError.value = (error as { message?: string }).message ?? 'The question did not reach the house. Try again.'
  } finally {
    asking.value = false
    if (conversation.value) setTimeout(() => questionInput.value?.focus(), 0)
  }
}

/** Shows a found piece of evidence to the person being questioned; their reaction becomes the reply. */
async function showEvidence() {
  const person = conversation.value
  if (!person || !shown.value || asking.value) return
  const clue = props.view.clues.find((c) => c.id === shown.value)
  asked.value = clue ? `You show ${clue.title.toLowerCase()}.` : ''
  reply.value = ''
  talkError.value = ''
  asking.value = true
  try {
    const answer = await props.bridge.present(person.id, shown.value)
    speak(answer.result.text)
    emit('game', answer.game)
    cardsFor(answer.result.new_clues, answer.game)
  } catch (error) {
    talkError.value = (error as { message?: string }).message ?? 'That could not be shown. Try again.'
  } finally {
    asking.value = false
    shown.value = ''
  }
}

function leaveConversation() {
  runtime?.endConversation()
}

function updateSettings(patch: Partial<GameSettings>) {
  if (patch.quality && patch.quality !== settings.value.quality) qualityChanged.value = true
  settings.value = { ...settings.value, ...patch }
  saveSettings(settings.value)
  runtime?.setSettings(settings.value)
}

const frameCaps: { id: FrameCap; label: string; detail: string }[] = [
  { id: 0, label: 'No limit', detail: 'As smooth as your screen and graphics allow.' },
  { id: 60, label: '60 FPS', detail: 'Steady on fast screens.' },
  { id: 30, label: '30 FPS', detail: 'Cooler and quieter; saves battery.' },
]

const qualities: { id: Quality; label: string; detail: string }[] = [
  { id: 'low', label: 'Low', detail: 'No shadows, lower resolution. For older laptops.' },
  { id: 'balanced', label: 'Balanced', detail: 'Moonlight shadows and glow. Made for integrated graphics.' },
  { id: 'high', label: 'High', detail: 'Sharper shadows and firelight shadows.' },
]
</script>

<template>
  <div class="game" :class="{ active }">
    <canvas ref="canvas" class="view" tabindex="0" aria-label="Midnight Mansion, 3D view" />

    <div v-if="!ready && !failed" class="cover loading" role="status">
      <h2>Hale House</h2>
      <p>{{ props.view.victim.name }}, {{ props.view.victim.role }}, has been found dead. The storm has cut the house off
        until dawn.</p>
      <div class="bar" :aria-valuenow="Math.round(loading.progress * 100)" aria-valuemin="0" aria-valuemax="100" role="progressbar">
        <span :style="{ width: `${loading.progress * 100}%` }" />
      </div>
      <p class="muted">{{ loading.label }}…</p>
    </div>

    <div v-if="failed" class="cover" role="alert">
      <p>{{ failed }}</p>
    </div>

    <template v-if="ready">
      <!-- The heads-up display steps aside while the journal or the verdict covers the house. -->
      <template v-if="!journalOpen && !closed">
        <div v-if="active && !inspecting && !examining && !conversation" class="reticle" :class="{ hot: prompt }" aria-hidden="true" />
        <p v-if="active && prompt" class="prompt"><kbd>E</kbd> {{ prompt }}</p>

        <div class="status" aria-live="polite">
          <span class="clock">{{ props.view.clock }}</span>
          <span>Act {{ props.view.act }}: {{ props.view.act_title }}</span>
        </div>
        <p class="objective">{{ objective }} <span class="journal-key"><kbd>J</kbd> journal</span></p>

        <!-- The newest card in full; earlier ones shrink to their titles so they do not cover the view. -->
        <ol class="cards" aria-live="polite" aria-label="New evidence">
          <li v-for="(c, i) in cards" :key="c.key" class="card" :class="{ earlier: i < cards.length - 1 }">
            <p class="card-kicker">New evidence, from {{ c.source }}</p>
            <h3>{{ c.title }}</h3>
            <p class="card-text">{{ c.text }}</p>
          </li>
        </ol>

        <ol class="messages" aria-live="polite">
          <li v-for="m in messages" :key="m.id" :class="m.kind">
            <strong v-if="m.title">{{ m.title }}</strong>
            <span>{{ m.text }}</span>
          </li>
        </ol>
      </template>

      <aside v-if="inspecting" class="inspect" aria-live="polite">
        <h3>{{ inspecting.title }}</h3>
        <p>{{ inspecting.text }}</p>
        <p class="muted keys">Move the mouse or use the arrow keys to turn it. Scroll to bring it closer. <kbd>E</kbd> or <kbd>Esc</kbd> to put it back.</p>
      </aside>

      <section v-if="conversation" class="talk" :aria-label="`Conversation with ${conversation.name}`">
        <header class="talk-head">
          <h3>{{ conversation.name }}</h3>
          <p class="muted keys">
            <template v-if="conversation.suspect">{{ props.view.questions_left }} of {{ props.view.question_budget }} questions left tonight. </template>
            <kbd>Enter</kbd> asks, <kbd>Esc</kbd> leaves.
          </p>
        </header>
        <p v-if="asked" class="asked">“{{ asked }}”</p>
        <p ref="saidBox" class="said" aria-live="polite">
          <template v-if="reply">{{ reply }}</template>
          <span v-else-if="asking" class="muted">{{ talkWords.He }} considers the question…</span>
          <span v-else class="muted">{{ talkWords.He }} waits for your question.</span>
        </p>
        <p v-if="talkError" class="trouble" role="alert">{{ talkError }}</p>
        <div class="talk-controls">
          <form class="ask" @submit.prevent="askQuestion('polite')">
            <label class="visually-hidden" for="question">Your question</label>
            <input id="question" ref="questionInput" v-model="question" type="text" maxlength="300" autocomplete="off"
                   placeholder="Where were you at ten o'clock?" :disabled="asking" />
            <button class="button" type="submit" :disabled="asking || !question.trim()">Ask</button>
            <button class="button quiet" type="button" :disabled="asking || !question.trim()"
                    :title="`Ask sharply. ${talkWords.He} may resent it.`" @click="askQuestion('accusatory')">Press {{ talkWords.him }}</button>
          </form>
          <form v-if="conversation.suspect && props.view.clues.length" class="ask show" @submit.prevent="showEvidence">
            <label class="visually-hidden" for="show">Evidence to show</label>
            <select id="show" v-model="shown" :disabled="asking">
              <option value="" disabled>Show {{ talkWords.him }} something you found…</option>
              <option v-for="c in props.view.clues" :key="c.id" :value="c.id">{{ c.title }}</option>
            </select>
            <button class="button quiet" type="submit" :disabled="asking || !shown">Show it</button>
          </form>
          <button class="button quiet leave" type="button" @click="leaveConversation">Leave</button>
        </div>
      </section>

      <MysteryJournal v-if="journalOpen" :view="props.view" :bridge="props.bridge" @game="emit('game', $event)" @close="closeJournal" />

      <div v-if="closed && props.view.verdict" class="cover verdict" role="dialog" aria-labelledby="verdict-title">
        <p class="kicker">{{ props.view.clock }}, {{ props.view.victim.name }}</p>
        <h2 id="verdict-title">{{ props.view.verdict.solved ? 'Case closed' : 'The case stays open' }}</h2>
        <p>{{ props.view.verdict.epilogue }}</p>
        <p class="muted">
          {{ props.view.verdict.questions_used }} {{ props.view.verdict.questions_used === 1 ? 'question' : 'questions' }} asked,
          {{ props.view.verdict.hints_used }} {{ props.view.verdict.hints_used === 1 ? 'hint' : 'hints' }} taken.
        </p>
        <div class="actions">
          <button class="button" type="button" @click="emit('newCase')">Take a new case</button>
          <NuxtLink class="button quiet" to="/games/mystery/leaderboard">Leaderboard</NuxtLink>
          <NuxtLink class="button quiet" to="/">Back to games</NuxtLink>
        </div>
      </div>

      <dl v-if="settings.debug && stats" class="debug">
        <div><dt>FPS</dt><dd>{{ stats.fps }}</dd></div>
        <div><dt>Draw calls</dt><dd>{{ stats.drawCalls }}</dd></div>
        <div><dt>Resolution</dt><dd>{{ stats.scale }}%</dd></div>
        <div><dt>Room</dt><dd>{{ stats.room }}</dd></div>
        <div><dt>Target</dt><dd>{{ stats.target }}</dd></div>
        <div><dt>Position</dt><dd>{{ stats.position }}</dd></div>
      </dl>

      <div v-if="!active" class="cover menu">
        <template v-if="menu === 'pause'">
          <h2>{{ messageId === 0 && !stats ? 'The library' : 'Paused' }}</h2>
          <p class="muted">The clock only moves when you investigate: searching, reading files and asking questions.</p>
          <div class="actions">
            <button class="button" type="button" autofocus @click="enter">{{ messageId === 0 ? 'Enter the library' : 'Resume' }}</button>
            <button class="button quiet" type="button" @click="menu = 'controls'">Controls</button>
            <button class="button quiet" type="button" @click="menu = 'settings'">Settings</button>
            <NuxtLink class="button quiet" to="/">Back to games</NuxtLink>
          </div>
        </template>
        <template v-else-if="menu === 'controls'">
          <h2>Controls</h2>
          <table class="controls">
            <tbody>
              <tr><th scope="row">Look</th><td>Mouse, or the arrow keys (Page Up / Page Down to look up and down)</td></tr>
              <tr><th scope="row">Walk</th><td>W A S D, or the up and down arrows</td></tr>
              <tr><th scope="row">Walk carefully / hurry</th><td>Hold Ctrl / hold Shift</td></tr>
              <tr><th scope="row">Use, open, search, pick up</th><td>E, or click</td></tr>
              <tr><th scope="row">Pause</th><td>Esc</td></tr>
              <tr><th scope="row">Performance overlay</th><td>F3</td></tr>
            </tbody>
          </table>
          <button class="button" type="button" @click="menu = 'pause'">Back</button>
        </template>
        <template v-else>
          <h2>Settings</h2>
          <div class="field">
            <label for="sensitivity">Mouse sensitivity</label>
            <input id="sensitivity" type="range" min="0.2" max="3" step="0.1" :value="settings.sensitivity"
                   @input="updateSettings({ sensitivity: Number(($event.target as HTMLInputElement).value) })" />
          </div>
          <div class="field">
            <label for="volume">Volume</label>
            <input id="volume" type="range" min="0" max="1" step="0.05" :value="settings.volume"
                   @input="updateSettings({ volume: Number(($event.target as HTMLInputElement).value) })" />
          </div>
          <label class="check"><input type="checkbox" :checked="settings.invertY"
                                      @change="updateSettings({ invertY: ($event.target as HTMLInputElement).checked })" /> Invert up and down</label>
          <label class="check"><input type="checkbox" :checked="settings.reduceMotion"
                                      @change="updateSettings({ reduceMotion: ($event.target as HTMLInputElement).checked })" /> Reduce motion (no head bob)</label>
          <fieldset class="quality">
            <legend>Graphics</legend>
            <label v-for="q in qualities" :key="q.id" class="check">
              <input type="radio" name="quality" :checked="settings.quality === q.id" @change="updateSettings({ quality: q.id })" />
              <span><strong>{{ q.label }}</strong> {{ q.detail }}</span>
            </label>
          </fieldset>
          <fieldset class="quality">
            <legend>Frame rate limit</legend>
            <label v-for="c in frameCaps" :key="c.id" class="check">
              <input type="radio" name="frame-cap" :checked="settings.frameCap === c.id" @change="updateSettings({ frameCap: c.id })" />
              <span><strong>{{ c.label }}</strong> {{ c.detail }}</span>
            </label>
          </fieldset>
          <p v-if="qualityChanged" class="notice">The new graphics setting applies when you reload the page.</p>
          <button class="button" type="button" @click="menu = 'pause'">Back</button>
        </template>
      </div>
    </template>
  </div>
</template>

<style scoped>
.game {
  position: relative;
  width: 100%;
  /* The page (pages/games/mystery.vue) measures what the header leaves of the window; nothing may overflow it. */
  height: var(--game-height, calc(100dvh - 4.5rem));
  min-height: 480px;
  background: #000;
  overflow: hidden;
  user-select: none;
}

.view {
  width: 100%;
  height: 100%;
  display: block;
  outline: none;
}

.cover {
  position: absolute;
  inset: 0;
  display: grid;
  align-content: center;
  justify-items: start;
  padding: clamp(1.5rem, 8vw, 7rem);
  background: linear-gradient(90deg, rgba(5, 7, 12, 0.92) 0%, rgba(5, 7, 12, 0.7) 45%, rgba(5, 7, 12, 0.25) 100%);
  gap: 1rem;
}

.cover h2 {
  font-size: var(--step-4);
}

.cover p {
  max-width: 46ch;
  margin: 0;
}

.loading {
  background: #05070c;
}

.bar {
  width: min(28rem, 80vw);
  height: 4px;
  background: rgba(232, 226, 214, 0.15);
}

.bar span {
  display: block;
  height: 100%;
  background: var(--candle);
  transition: width 0.3s ease;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.reticle {
  position: absolute;
  left: 50%;
  top: 50%;
  width: 6px;
  height: 6px;
  margin: -3px 0 0 -3px;
  border-radius: 50%;
  background: rgba(232, 226, 214, 0.55);
  pointer-events: none;
  transition: transform 0.12s ease, background 0.12s ease;
}

.reticle.hot {
  background: var(--candle);
  transform: scale(1.6);
}

.prompt {
  position: absolute;
  left: 50%;
  top: calc(50% + 2.2rem);
  transform: translateX(-50%);
  margin: 0;
  padding: 0.35rem 0.8rem;
  background: rgba(5, 7, 12, 0.7);
  border-radius: var(--radius-small);
  pointer-events: none;
  white-space: nowrap;
}

kbd {
  display: inline-block;
  min-width: 1.5em;
  padding: 0 0.35em;
  margin-right: 0.35em;
  border: 1px solid var(--bone-dim);
  border-radius: 3px;
  font: 700 0.85em/1.5 var(--text);
  text-align: center;
}

.status {
  position: absolute;
  top: 1rem;
  left: 1rem;
  display: flex;
  gap: 1rem;
  align-items: baseline;
  padding: 0.3rem 0.7rem;
  background: rgba(5, 7, 12, 0.55);
  border-radius: var(--radius-small);
  font-size: var(--step--1);
}

.clock {
  font-family: var(--display);
  font-size: var(--step-1);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.objective {
  position: absolute;
  top: 3.6rem;
  left: 1rem;
  margin: 0;
  padding: 0.25rem 0.7rem;
  background: rgba(5, 7, 12, 0.55);
  border-radius: var(--radius-small);
  color: var(--bone);
  font-size: var(--step--1);
}

.messages {
  position: absolute;
  left: 1rem;
  bottom: 1rem;
  width: min(30rem, calc(100% - 2rem));
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: 0.5rem;
}

.messages li {
  padding: 0.6rem 0.9rem;
  background: rgba(5, 7, 12, 0.82);
  border-left: 3px solid var(--bone-dim);
  display: grid;
  gap: 0.2rem;
}

.messages li.clue {
  border-color: var(--candle);
}

.messages li.locked,
.messages li.error {
  border-color: var(--danger);
}

.inspect {
  position: absolute;
  right: 1rem;
  top: 50%;
  transform: translateY(-50%);
  width: min(22rem, 40vw);
  padding: 1rem 1.2rem;
  background: rgba(5, 7, 12, 0.82);
  border-left: 3px solid var(--candle);
}

.inspect h3 {
  font-size: var(--step-2);
}

.keys {
  font-size: var(--step--1);
}

.talk {
  /* The lower third: the person spoken to is framed above it (runtime TALK_SHOT). */
  position: absolute;
  left: 50%;
  bottom: 1rem;
  transform: translateX(-50%);
  width: min(64rem, calc(100% - 2rem));
  max-height: calc(33.3% - 1rem);
  display: flex;
  flex-direction: column;
  padding: 0.7rem 1.25rem 0.8rem;
  background: rgba(5, 7, 12, 0.86);
  border-top: 2px solid var(--candle);
  user-select: text;
}

.talk-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 1rem;
  flex-wrap: wrap;
}

.talk h3 {
  font-size: var(--step-1);
  margin: 0 0 0.25rem;
}

.talk .asked {
  margin: 0 0 0.2rem;
  color: var(--bone-dim);
  font-style: italic;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.talk .said {
  flex: 1 1 auto;
  margin: 0 0 0.6rem;
  min-height: 1.55em;
  overflow-y: auto;
  scrollbar-width: thin;
  scrollbar-color: rgba(232, 226, 214, 0.28) transparent;
  font-size: var(--step-0);
  line-height: 1.55;
}

.talk .trouble {
  margin: 0 0 0.5rem;
  color: var(--danger);
}

.talk-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.5rem;
}

/* Each form keeps to one line; on a narrow window the forms themselves wrap. */
.talk-controls .ask {
  flex: 1 1 26rem;
  flex-wrap: nowrap;
}

.talk-controls .show {
  flex: 1 1 20rem;
  flex-wrap: nowrap;
}

.ask {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.ask input {
  flex: 1 1 16rem;
  min-width: 0;
  min-height: 44px;
  padding: 0.6em 0.75em;
  border: 1px solid var(--stone-edge);
  border-radius: var(--radius-small);
  background: var(--night-deep);
  color: var(--bone);
  font: inherit;
}

.ask input:focus-visible {
  outline-offset: 0;
  border-color: var(--candle);
}

.talk .keys {
  margin: 0;
}

.journal-key {
  margin-left: 0.75rem;
  color: var(--bone-dim);
}

.cards {
  position: absolute;
  top: 1rem;
  right: 1rem;
  width: min(26rem, 40vw);
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: 0.6rem;
}

.card {
  padding: 0.8rem 1rem 0.9rem;
  background: rgba(9, 13, 24, 0.9);
  border-left: 3px solid var(--candle);
}

.card h3 {
  font-size: var(--step-1);
  margin: 0.15rem 0 0.35rem;
}

.card p {
  margin: 0;
}

.card-kicker {
  font-size: var(--step--1);
  color: var(--candle);
}

.card.earlier {
  padding-block: 0.45rem 0.5rem;
  background: rgba(9, 13, 24, 0.75);
}

.card.earlier h3 {
  font-size: var(--step-0);
  margin: 0;
}

.card.earlier .card-text {
  display: none;
}

.ask select {
  flex: 1 1 10rem;
  min-width: 0;
  min-height: 44px;
  padding: 0.5em 0.6em;
  border: 1px solid var(--stone-edge);
  border-radius: var(--radius-small);
  background: var(--night-deep);
  color: var(--bone);
  font: inherit;
}

.verdict {
  background: rgba(5, 7, 12, 0.88);
}

.verdict .kicker {
  color: var(--candle);
}

.debug {
  position: absolute;
  right: 1rem;
  top: 1rem;
  margin: 0;
  padding: 0.5rem 0.8rem;
  background: rgba(0, 0, 0, 0.7);
  font-size: var(--step--1);
  font-variant-numeric: tabular-nums;
}

.debug div {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
}

.debug dd {
  margin: 0;
}

.controls th {
  text-align: left;
  padding: 0.25rem 1.5rem 0.25rem 0;
  font-weight: 600;
}

.check {
  display: flex;
  gap: 0.6rem;
  align-items: baseline;
  margin-bottom: 0.6rem;
}

.quality {
  border: 1px solid var(--stone-edge);
  padding: 0.75rem 1rem;
  margin: 0.5rem 0 1rem;
  max-width: 34rem;
}

.field input[type='range'] {
  width: min(20rem, 70vw);
}
</style>
