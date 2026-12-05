<script setup lang="ts">
// The detective's journal: what has been found, who is in the house, what happened when, the case files, and the
// accusation. Opens over the 3D view (J); the house keeps its state while it is open.
import type { Clue, GameBridge, GameView } from '~/game/types'

const props = defineProps<{ view: GameView; bridge: GameBridge }>()
const emit = defineEmits<{ game: [view: GameView]; close: [] }>()

type Tab = 'evidence' | 'people' | 'notes' | 'files' | 'accuse'
const tab = ref<Tab>('evidence')
const tabs: { id: Tab; label: string }[] = [
  { id: 'evidence', label: 'Evidence' }, { id: 'people', label: 'People' }, { id: 'notes', label: 'Notes' },
  { id: 'files', label: 'Case files' }, { id: 'accuse', label: 'Accuse' },
]

const KINDS: { kind: Clue['kind']; label: string }[] = [
  { kind: 'physical', label: 'Physical traces' }, { kind: 'forensic', label: 'Forensic' },
  { kind: 'document', label: 'Documents' }, { kind: 'testimony', label: 'Testimony' },
]
const grouped = computed(() => KINDS.map((k) => ({ ...k, clues: props.view.clues.filter((c) => c.kind === k.kind) }))
  .filter((g) => g.clues.length))

/** A phrase from the case data as a sentence: capital first letter, one full stop at the end. */
function sentence(text: string) {
  const t = text.trim()
  const capital = t.charAt(0).toUpperCase() + t.slice(1)
  return /[.!?]$/.test(capital) ? capital : `${capital}.`
}

// Case files
const query = ref('')
const passages = ref<{ document: string; text: string }[]>([])
const searching = ref(false)
const filesError = ref('')
async function searchFiles() {
  const text = query.value.trim()
  if (!text || searching.value) return
  searching.value = true
  filesError.value = ''
  try {
    const reply = await props.bridge.files(text)
    passages.value = reply.result.passages
    emit('game', reply.game)
  } catch (error) {
    filesError.value = (error as { message?: string }).message ?? 'The files could not be searched. Try again.'
  } finally {
    searching.value = false
  }
}

// Hints
const hint = ref('')
async function askHint() {
  try {
    const reply = await props.bridge.hint()
    hint.value = reply.result.text
    emit('game', reply.game)
  } catch (error) {
    hint.value = (error as { message?: string }).message ?? 'No hint could be given just now.'
  }
}

// Accusation
const accused = ref('')
const weapon = ref('')
const cited = ref<string[]>([])
const confirming = ref<{ summary: string; evidence: string[] } | null>(null)
const accuseError = ref('')
const busy = ref(false)
const canAccuse = computed(() => accused.value && weapon.value && !busy.value)
function toggleCite(id: string) {
  if (cited.value.includes(id)) cited.value = cited.value.filter((c) => c !== id)
  else if (cited.value.length < 5) cited.value = [...cited.value, id]
}
async function prepareAccusation() {
  if (!canAccuse.value) return
  busy.value = true
  accuseError.value = ''
  try {
    const reply = await props.bridge.accuse(accused.value, weapon.value, cited.value)
    confirming.value = { summary: reply.summary, evidence: reply.evidence }
    emit('game', reply.game)
  } catch (error) {
    accuseError.value = (error as { message?: string }).message ?? 'The accusation could not be made. Try again.'
  } finally {
    busy.value = false
  }
}
async function answer(yes: boolean) {
  busy.value = true
  try {
    const reply = await props.bridge.confirm(yes)
    confirming.value = null
    emit('game', reply.game)
    if (yes) emit('close')
  } catch (error) {
    accuseError.value = (error as { message?: string }).message ?? 'Something went wrong. Try again.'
  } finally {
    busy.value = false
  }
}

const panel = ref<HTMLElement | null>(null)
onMounted(() => panel.value?.focus())
</script>

<template>
  <section ref="panel" class="journal" tabindex="-1" aria-label="Your journal" @keydown.esc.stop="emit('close')">
    <nav class="rail" aria-label="Journal sections">
      <h2>Journal</h2>
      <button v-for="t in tabs" :key="t.id" type="button" :aria-current="tab === t.id ? 'page' : undefined"
              :class="{ on: tab === t.id }" @click="tab = t.id">
        {{ t.label }}<span v-if="t.id === 'evidence' && props.view.clues.length" class="count">{{ props.view.clues.length }}</span>
      </button>
      <div class="help">
        <button type="button" class="button quiet" @click="askHint">Ask for a hint</button>
        <p v-if="hint" class="hint" role="status">{{ hint }}</p>
      </div>
      <button type="button" class="button close" @click="emit('close')">Back to the house</button>
    </nav>

    <div class="page">
      <template v-if="tab === 'evidence'">
        <h3>Evidence</h3>
        <p v-if="!props.view.clues.length" class="muted">Nothing recorded yet. Examine the body and search the room.</p>
        <section v-for="group in grouped" :key="group.kind" class="group">
          <h4>{{ group.label }}</h4>
          <article v-for="clue in group.clues" :key="clue.id" class="clue">
            <h5>{{ clue.title }}</h5>
            <p>{{ clue.text }}</p>
            <p class="muted source">From {{ clue.source }}<template v-if="clue.confidence === 'unverified'">, not yet confirmed</template></p>
          </article>
        </section>
      </template>

      <template v-else-if="tab === 'people'">
        <h3>People</h3>
        <article class="person victim">
          <h5>{{ props.view.victim.name }}</h5>
          <p class="muted">{{ sentence(props.view.victim.role) }} Found dead in the {{ props.view.murder_room.replaceAll('_', ' ') }}.</p>
        </article>
        <article v-for="s in props.view.suspects" :key="s.id" class="person">
          <h5>{{ s.name }} <span class="muted">{{ s.role }}, {{ s.age }}</span></h5>
          <p>{{ sentence(`Wears ${s.outfit}`) }}</p>
          <p class="muted">{{ sentence(s.personality) }} Seems {{ s.mood }}; trust {{ s.trust }}.</p>
        </article>
      </template>

      <template v-else-if="tab === 'notes'">
        <h3>Notes</h3>
        <p v-if="!props.view.journal.length" class="muted">Your notes fill in as you investigate.</p>
        <ol class="notes">
          <li v-for="(entry, i) in [...props.view.journal].reverse()" :key="i"><span class="at">{{ entry.at }}</span> {{ entry.text }}</li>
        </ol>
      </template>

      <template v-else-if="tab === 'files'">
        <h3>Case files</h3>
        <p class="muted">The household's papers and the doctor's notes. Searching them takes time on the clock.</p>
        <ul class="documents">
          <li v-for="d in props.view.documents" :key="d">{{ d }}</li>
        </ul>
        <form class="ask" @submit.prevent="searchFiles">
          <label class="visually-hidden" for="files-query">What to look for in the files</label>
          <input id="files-query" v-model="query" type="text" maxlength="200" autocomplete="off" placeholder="cause of death" :disabled="searching" />
          <button class="button" type="submit" :disabled="searching || !query.trim()">Search the files</button>
        </form>
        <p v-if="filesError" class="trouble" role="alert">{{ filesError }}</p>
        <article v-for="(p, i) in passages" :key="i" class="clue">
          <h5>{{ p.document }}</h5>
          <p>{{ p.text }}</p>
        </article>
      </template>

      <template v-else>
        <h3>Accuse</h3>
        <template v-if="!confirming">
          <p class="muted">Name the killer and the weapon. Cite the evidence that proves it. There is no taking it back.</p>
          <fieldset class="choice">
            <legend>Who killed {{ props.view.victim.name }}?</legend>
            <label v-for="s in props.view.suspects" :key="s.id" class="option">
              <input v-model="accused" type="radio" name="accused" :value="s.id" /> {{ s.name }}, {{ s.role }}
            </label>
          </fieldset>
          <fieldset class="choice">
            <legend>With what?</legend>
            <label v-for="w in props.view.weapons" :key="w.id" class="option">
              <input v-model="weapon" type="radio" name="weapon" :value="w.id" /> {{ w.name }}
            </label>
          </fieldset>
          <fieldset class="choice">
            <legend>Evidence you cite (up to five)</legend>
            <p v-if="!props.view.clues.length" class="muted">You have no evidence yet.</p>
            <label v-for="c in props.view.clues" :key="c.id" class="option">
              <input type="checkbox" :checked="cited.includes(c.id)" :disabled="!cited.includes(c.id) && cited.length >= 5"
                     @change="toggleCite(c.id)" /> {{ c.title }}
            </label>
          </fieldset>
          <p v-if="accuseError" class="trouble" role="alert">{{ accuseError }}</p>
          <button class="button" type="button" :disabled="!canAccuse" @click="prepareAccusation">Make the accusation</button>
        </template>
        <div v-else class="confirm" role="alertdialog" aria-labelledby="confirm-q">
          <h4 id="confirm-q">Are you sure?</h4>
          <p>{{ confirming.summary }}</p>
          <ul v-if="confirming.evidence.length"><li v-for="e in confirming.evidence" :key="e">{{ e }}</li></ul>
          <p v-else class="muted">You cite no evidence.</p>
          <div class="actions">
            <button class="button" type="button" :disabled="busy" @click="answer(true)">Yes, accuse</button>
            <button class="button quiet" type="button" :disabled="busy" @click="answer(false)">Not yet</button>
          </div>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.journal {
  position: absolute;
  inset: 1.5rem clamp(1rem, 6vw, 6rem);
  display: grid;
  grid-template-columns: 13rem 1fr;
  background: rgba(9, 13, 24, 0.96);
  border: 1px solid var(--stone-edge);
  border-top: 3px solid var(--candle);
  outline: none;
  user-select: text;
}

.rail {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  padding: 1rem 0.75rem;
  border-right: 1px solid var(--stone-edge);
}

.rail h2 {
  font-size: var(--step-2);
  margin: 0 0 0.75rem 0.5rem;
}

.rail > button:not(.button) {
  display: flex;
  justify-content: space-between;
  padding: 0.5rem;
  background: none;
  border: 0;
  border-left: 3px solid transparent;
  color: var(--bone-dim);
  font: 600 var(--step-0) / 1.2 var(--text);
  text-align: left;
  cursor: pointer;
}

.rail > button.on {
  color: var(--bone);
  border-left-color: var(--candle);
  background: rgba(242, 178, 92, 0.08);
}

.count {
  color: var(--candle);
  font-variant-numeric: tabular-nums;
}

.help {
  margin-top: auto;
  display: grid;
  gap: 0.5rem;
}

.hint {
  font-size: var(--step--1);
  color: var(--bone);
  margin: 0;
}

.close {
  margin-top: 0.75rem;
}

.page {
  overflow-y: auto;
  scrollbar-width: thin; /* a dark, quiet scrollbar instead of the bright default */
  scrollbar-color: rgba(232, 226, 214, 0.28) transparent;
  padding: 1.25rem 1.75rem 2rem;
  max-width: 52rem;
}

.page h3 {
  font-size: var(--step-2);
  margin: 0 0 0.75rem;
}

.group h4,
.choice legend {
  font: 700 var(--step--1) / 1.3 var(--text);
  color: var(--candle);
  margin: 1.25rem 0 0.5rem;
}

.clue,
.person {
  padding: 0.6rem 0 0.75rem;
  border-bottom: 1px solid rgba(59, 65, 82, 0.6);
}

.clue h5,
.person h5 {
  font: 700 var(--step-0) / 1.3 var(--text);
  margin: 0 0 0.25rem;
}

.clue p,
.person p {
  margin: 0 0 0.25rem;
  max-width: 62ch;
}

.source {
  font-size: var(--step--1);
}

.victim h5 {
  color: var(--danger);
}

.notes {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 0.4rem;
}

.at {
  display: inline-block;
  min-width: 3.5rem;
  color: var(--candle);
  font-variant-numeric: tabular-nums;
}

.documents {
  margin: 0 0 1rem;
  padding-left: 1.2rem;
  color: var(--bone-dim);
}

.ask {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 1rem;
}

.ask input {
  flex: 1 1 16rem;
  min-height: 44px;
  padding: 0.6em 0.75em;
  border: 1px solid var(--stone-edge);
  border-radius: var(--radius-small);
  background: var(--night-deep);
  color: var(--bone);
  font: inherit;
}

.choice {
  border: 0;
  padding: 0;
  margin: 0 0 0.5rem;
  display: grid;
  gap: 0.3rem;
}

.option {
  display: flex;
  gap: 0.6rem;
  align-items: baseline;
}

.trouble {
  color: var(--danger);
}

.confirm {
  border-left: 3px solid var(--danger);
  padding: 0.5rem 1rem;
  max-width: 44rem;
}

.confirm h4 {
  font-size: var(--step-1);
  margin: 0 0 0.5rem;
}

.actions {
  display: flex;
  gap: 0.75rem;
  margin-top: 1rem;
}

@media (max-width: 760px) {
  .journal {
    grid-template-columns: 1fr;
    inset: 0.5rem;
  }

  .rail {
    flex-direction: row;
    flex-wrap: wrap;
    border-right: 0;
    border-bottom: 1px solid var(--stone-edge);
  }
}
</style>
