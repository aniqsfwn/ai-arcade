<script setup lang="ts">
// Fridge Wars, steps 1 and 2 of the playable round: the studio in 3D with the fridge the player opens, the fridge's
// contents as cards to pick from, the allergy declaration, and Cook, which starts a round on the kitchen service.
// After Cook the round's stored events are played on the set as a staged show, one beat at a time with a caption
// saying who is doing what; the result follows when the show ends. Playwright reads the scene through
// window.__kitchenGame.
import type { ApiFailure } from '~/composables/useApi'
import type { FridgeItem, KitchenCatalogue, KitchenIngredient, RoundEvent, RoundView } from '~/composables/useKitchen'
import { FINISHED } from '~/composables/useKitchen'
import type { KitchenStudio } from '~/kitchen/studio'
import type { Beat } from '~/kitchen/show'
import { prefersReducedMotion, springEasing } from '~/kitchen/springs'
import { roundResult } from '~/kitchen/result'

const api = useKitchen()
const canvas = ref<HTMLCanvasElement | null>(null)
const root = ref<HTMLElement | null>(null)
const loading = ref(true)
const failure = ref('')
const notice = ref('')
const catalogue = ref<KitchenCatalogue | null>(null)
const round = ref<RoundView | null>(null)
const events = ref<RoundEvent[]>([])
const fridgeOpen = ref(false)
const picked = ref<string[]>([])                       // catalogue ids, in the order picked
const custom = ref<string[]>([])                       // the player's own entries
const customText = ref('')
const allergies = ref<string[]>([])                    // allergen ids
const otherAllergy = ref('')
const cooking = ref(false)
const justPicked = ref('')
let studio: KitchenStudio | null = null
let poll: ReturnType<typeof setInterval> | null = null
let draftTimer: ReturnType<typeof setTimeout> | null = null
let showTicker: ReturnType<typeof setInterval> | null = null
const caption = ref<Beat['caption'] | null>(null)
const showStarted = ref(false)
const showDone = ref(false)
// development only (NUXT_PUBLIC_DEV_TOOLS=true): ?replay=<round id> plays one of the player's finished rounds again
// from its stored events, through the show and the result card, with no new round and no model call
const replayId = (() => {
  const query = useRoute().query.replay
  return useRuntimeConfig().public.devTools && typeof query === 'string' ? query : ''
})()
// A visible control that plays the show at twice its pace
const fastForward = ref(false)
function toggleFast(): void {
  fastForward.value = !fastForward.value
  studio?.setShowSpeed(fastForward.value ? 2 : 1)
}
const beatStage = ref('')

const SHELVES: [string, string][] = [
  ['door', 'In the door'], ['dairy', 'Dairy'], ['meat', 'Meat, fish and tofu'], ['leftovers', 'Leftovers and jars'],
  ['crisper-left', 'Crisper drawer'], ['crisper-right', 'Crisper drawer'], ['fruit', 'Fruit'], ['herbs', 'Herbs'],
]
const STAGE_ORDER = ['inspecting_pantry', 'creating_recipe', 'reviewing_nutrition', 'validating_allergies', 'cooking',
  'judging']

const rules = computed(() => catalogue.value?.rules)
const cast = computed(() => rules.value?.cast ?? {})
const byId = computed(() => new Map((catalogue.value?.fridge ?? []).map((item) => [item.id, item])))
const shelves = computed(() => {
  const groups: { label: string; items: FridgeItem[] }[] = []
  for (const [shelf, label] of SHELVES) {
    const items = (catalogue.value?.fridge ?? []).filter((item) => item.shelf === shelf)
    const same = groups.find((g) => g.label === label)
    if (same) same.items.push(...items)
    else if (items.length) groups.push({ label, items })
  }
  return groups
})
const allergenLabel = computed(() => new Map((catalogue.value?.allergens ?? []).map((a) => [a.id, a.label])))
const count = computed(() => picked.value.length + custom.value.length)
const full = computed(() => count.value >= (rules.value?.max_ingredients ?? 12))
const otherAllergies = computed(() => otherAllergy.value.split(',').map((s) => s.trim()).filter(Boolean))
const allAllergies = computed(() => [...allergies.value, ...otherAllergies.value])
const canCook = computed(() => !cooking.value && round.value?.status === 'draft' &&
  count.value >= (rules.value?.min_ingredients ?? 1) && allAllergies.value.length <= (rules.value?.max_allergies ?? 10))
const phase = computed(() => !round.value ? 'loading' : round.value.status === 'draft' ? 'pick'
  : FINISHED.includes(round.value.status) ? 'done' : 'cooking')
// while the show plays, the card follows the show's beat, not the round (which may already be over)
const showing = computed(() => showStarted.value && !showDone.value)
const shownStage = computed(() => (showing.value ? beatStage.value || 'queued' : round.value?.stage ?? ''))
const stageIndex = computed(() => STAGE_ORDER.indexOf(shownStage.value))
// the end of the round, once the show has played it (or at once for a round finished before the page opened)
const result = computed(() => phase.value === 'done' && (showDone.value || !showStarted.value) && round.value
  ? roundResult(round.value, events.value, cast.value, rules.value?.pass_score ?? 7) : null)

function short(id: string): string {
  return (allergenLabel.value.get(id) ?? id).replace(/\s*\(.*\)$/, '').toLowerCase()
}
function conflicts(item: FridgeItem): string[] {
  return item.allergens.filter((a) => allergies.value.includes(a))
}
function stageText(stage: string): string {
  const name = (key: string, fallback: string) => cast.value[key]?.name ?? fallback
  return ({
    queued: 'Your order is in the queue',
    inspecting_pantry: `${name('inspector', 'The Pantry Inspector')} is checking your ingredients`,
    creating_recipe: `${name('chef', 'The Head Chef')} is writing a recipe`,
    reviewing_nutrition: `${name('nutritionist', 'The Nutritionist')} is reviewing the nutrition`,
    validating_allergies: 'The kitchen is checking every allergy',
    cooking: `${name('chef', 'The Head Chef')} is cooking`,
    judging: `${name('critic', 'The Food Critic')} is tasting`,
    redo_required: `${name('critic', 'The Food Critic')} sent it back: another try`,
    served: 'Served!',
    refused: 'Not served',
    failed: 'The kitchen had a problem',
  } as Record<string, string>)[stage] ?? stage.replaceAll('_', ' ')
}

function ingredients(): KitchenIngredient[] {
  const fromFridge = picked.value.flatMap((id) => {
    const item = byId.value.get(id)
    return item ? [{ name: item.name, quantity: item.quantity, unit: item.unit }] : []
  })
  return [...fromFridge, ...custom.value.map((name) => ({ name }))]
}

function syncScene() {
  const models: Record<string, string> = {}
  for (const id of picked.value) {
    const item = byId.value.get(id)
    if (item) models[id] = item.model
  }
  studio?.setPicked(models)
}

function saveSoon() {
  if (draftTimer) clearTimeout(draftTimer)
  draftTimer = setTimeout(() => {
    const id = round.value?.id
    if (id && round.value?.status === 'draft') api.saveDraft(id, ingredients(), allAllergies.value).catch(() => {})
  }, 800)
}

function toggle(item: FridgeItem) {
  if (phase.value !== 'pick') return
  const at = picked.value.indexOf(item.id)
  if (at >= 0) picked.value.splice(at, 1)
  else if (!full.value) {
    picked.value.push(item.id)
    justPicked.value = item.id
    setTimeout(() => { if (justPicked.value === item.id) justPicked.value = '' }, 700)
  }
  syncScene()
  saveSoon()
}

function addCustom() {
  const name = customText.value.trim().slice(0, 80)
  if (!name || full.value || custom.value.includes(name)) return
  custom.value.push(name)
  customText.value = ''
  saveSoon()
}

function removeCustom(name: string) {
  custom.value = custom.value.filter((n) => n !== name)
  saveSoon()
}

function toggleAllergy(id: string) {
  const at = allergies.value.indexOf(id)
  if (at >= 0) allergies.value.splice(at, 1)
  else allergies.value.push(id)
  saveSoon()
}

function setFridge(open: boolean) {
  if (phase.value !== 'pick' && open) return
  fridgeOpen.value = open
  studio?.setFridge(open)
}

async function cook() {
  if (!canCook.value || !round.value) return
  cooking.value = true
  notice.value = ''
  setFridge(false)
  try {
    const view = await api.cook(round.value.id, ingredients(), allAllergies.value)
    round.value = view
    events.value = view.events
    startShow(view.events)
    startPolling()
  } catch (error) {
    const f = error as ApiFailure
    notice.value = [f.message, ...Object.values(f.fields ?? {})].join(' ')
  } finally {
    cooking.value = false
  }
}

function startPolling() {
  if (poll) clearInterval(poll)
  poll = setInterval(async () => {
    const id = round.value?.id
    if (!id) return
    try {
      const last = events.value.at(-1)?.seq ?? 0
      const view = await api.round(id, last)
      events.value = [...events.value, ...view.events]
      round.value = { ...view, events: events.value }
      studio?.playEvents(view.events, cast.value)
      if (FINISHED.includes(view.status) && poll) {
        clearInterval(poll)
        poll = null
      }
    } catch {
      // a missed poll is retried on the next tick
    }
  }, 1200)
}

function startShow(list: RoundEvent[]) {
  showStarted.value = true
  showDone.value = false
  studio?.playEvents(list, cast.value)
  if (showTicker) clearInterval(showTicker)
  showTicker = setInterval(() => {
    if (studio?.showState.finished) {
      showDone.value = true
      if (showTicker) clearInterval(showTicker)
      showTicker = null
    }
  }, 250)
}

async function newRound() {
  try {
    const view = await api.open()
    round.value = view
    events.value = view.events
    picked.value = []
    custom.value = []
    caption.value = null
    beatStage.value = ''
    showStarted.value = false
    showDone.value = false
    studio?.resetShow()
    syncScene()
  } catch (error) {
    notice.value = (error as ApiFailure).message
  }
}

function restoreDraft(view: RoundView) {
  const names = new Map((catalogue.value?.fridge ?? []).map((item) => [item.name, item.id]))
  for (const ingredient of view.draft.ingredients ?? []) {
    const id = names.get(ingredient.name)
    if (id) picked.value.push(id)
    else custom.value.push(ingredient.name)
  }
  const ids = new Set((catalogue.value?.allergens ?? []).map((a) => a.id))
  const others: string[] = []
  for (const entry of view.draft.allergies ?? []) (ids.has(entry) ? allergies.value : others).push(entry)
  otherAllergy.value = others.join(', ')
}

function onResize() {
  studio?.resize()
}

onMounted(async () => {
  root.value?.style.setProperty('--spring', prefersReducedMotion() ? 'ease-out' : springEasing(3.2, 0.4, 600))
  try {
    // the round in progress if there is one; a new round only when there is none (the gateway allows ten new rounds
    // an hour per player, so a page load must not spend one)
    const openRound = async () => {
      const { active } = await api.list()
      return active ? api.round(active) : api.open()
    }
    const [{ KitchenStudio }, cat, view] = await Promise.all([import('~/kitchen/studio'), api.catalogue(),
      replayId ? api.round(replayId) : openRound()])
    catalogue.value = cat
    round.value = view
    events.value = view.events
    if (view.status === 'draft') restoreDraft(view)
    studio = new KitchenStudio(canvas.value!)
    studio.onFridgeClick = () => setFridge(!fridgeOpen.value)
    studio.onBeat = (beat) => {
      caption.value = beat.caption
      beatStage.value = beat.stage ?? ''
    }
    await studio.ready
    syncScene()
    if (phase.value === 'cooking' || replayId) {
      startShow(events.value)
      if (!replayId) startPolling()
    }
    window.addEventListener('resize', onResize)
    ;(window as unknown as { __kitchenGame: unknown }).__kitchenGame = {
      ready: true,
      stats: () => studio?.stats(),
      resetStats: () => studio?.resetStats(),
      state: () => ({ ...studio?.state(), phase: phase.value, picked: [...picked.value], allergies: allAllergies.value,
        round: round.value?.status, stage: round.value?.stage, caption: caption.value, showDone: showDone.value }),
    }
  } catch (error) {
    failure.value = (error as ApiFailure).message ?? String(error)
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  if (poll) clearInterval(poll)
  if (draftTimer) clearTimeout(draftTimer)
  if (showTicker) clearInterval(showTicker)
  studio?.dispose()
})
</script>

<template>
  <div ref="root" class="kitchen" :class="{ open: fridgeOpen }">
    <canvas ref="canvas" class="view" aria-label="The Fridge Wars studio: Rocco at his station and the fridge" />
    <p v-if="loading" class="status" role="status">Setting up the studio…</p>
    <p v-else-if="failure" class="status bad" role="alert">{{ failure }}</p>

    <template v-if="!loading && !failure">
      <div v-if="phase === 'pick' && !fridgeOpen" class="left">
        <section class="card intro">
          <h2>Fridge Wars</h2>
          <p>Open the fridge and pick what you have. Tell the kitchen your allergies, then press Cook: Rocco makes a
            dish from it, Juniper checks it, Montague judges it.</p>
        </section>
        <section class="card allergies" aria-labelledby="allergy-title">
          <h3 id="allergy-title">Any allergies?</h3>
          <div class="chips">
            <button v-for="a in catalogue!.allergens" :key="a.id" type="button" class="chip"
              :aria-pressed="allergies.includes(a.id)" @click="toggleAllergy(a.id)">{{ short(a.id) }}</button>
          </div>
          <label class="other">Something else
            <input v-model="otherAllergy" type="text" maxlength="200" placeholder="for example kiwi" @input="saveSoon">
          </label>
        </section>
      </div>

      <aside v-if="fridgeOpen" class="card fridge" aria-label="Your fridge">
        <header class="fridge-head">
          <h2>Your fridge</h2>
          <button type="button" class="close" @click="setFridge(false)">Close the fridge</button>
        </header>
        <div class="shelves">
          <section v-for="shelf in shelves" :key="shelf.label" class="shelf">
            <h3>{{ shelf.label }}</h3>
            <ul class="items">
              <li v-for="item in shelf.items" :key="item.id">
                <button type="button" class="item" :class="{ pop: justPicked === item.id, clash: conflicts(item).length }"
                  :aria-pressed="picked.includes(item.id)" :disabled="full && !picked.includes(item.id)"
                  @click="toggle(item)">
                  <span class="name">{{ item.name }}</span>
                  <span class="qty">{{ item.quantity }} {{ item.unit }}</span>
                  <span v-if="item.allergens.length" class="tags">
                    <span v-for="a in item.allergens" :key="a" class="tag" :class="{ hit: allergies.includes(a) }">{{ short(a) }}</span>
                  </span>
                </button>
              </li>
            </ul>
          </section>
          <form class="add" @submit.prevent="addCustom">
            <label>Something not on the shelves?
              <input v-model="customText" type="text" maxlength="80" placeholder="for example leftover curry">
            </label>
            <button type="submit" class="small" :disabled="!customText.trim() || full">Add</button>
          </form>
        </div>
      </aside>

      <div v-if="phase === 'pick'" class="card bar">
        <button type="button" class="big fridge-button" @click="setFridge(!fridgeOpen)">
          {{ fridgeOpen ? 'Close the fridge' : 'Open the fridge' }}
        </button>
        <div class="basket" aria-live="polite">
          <p class="count"><strong>{{ count }}</strong> of {{ rules?.max_ingredients }} picked</p>
          <ul class="picked">
            <li v-for="id in picked" :key="id">
              <button type="button" class="chip on" :aria-label="`Put back ${byId.get(id)?.name}`" @click="toggle(byId.get(id)!)">
                {{ byId.get(id)?.name }} <span aria-hidden="true">×</span>
              </button>
            </li>
            <li v-for="name in custom" :key="name">
              <button type="button" class="chip on own" :aria-label="`Remove ${name}`" @click="removeCustom(name)">
                {{ name }} <span aria-hidden="true">×</span>
              </button>
            </li>
          </ul>
        </div>
        <button type="button" class="big cook" :disabled="!canCook" @click="cook">
          {{ cooking ? 'Sending…' : 'Cook!' }}
        </button>
        <p v-if="notice" class="notice-line" role="alert">{{ notice }}</p>
      </div>

      <section v-if="(phase === 'cooking' || phase === 'done') && !result" class="card progress" aria-live="polite">
        <h2>{{ stageText(showing ? shownStage : round!.stage || round!.status) }}</h2>
        <ol class="stages">
          <li v-for="(s, i) in STAGE_ORDER" :key="s"
            :class="{ done: (phase === 'done' && !showing) || i < stageIndex, now: i === stageIndex && (showing || phase === 'cooking') }">
            {{ stageText(s) }}
          </li>
        </ol>
        <button v-if="showing" type="button" class="small fast" :aria-pressed="fastForward"
          @click="toggleFast">{{ fastForward ? 'Normal speed' : 'Fast forward' }}</button>
      </section>

      <section v-if="result" class="card result-card" :class="{ served: result.served }" aria-labelledby="result-title">
        <h2 id="result-title">{{ result.title }}</h2>
        <p v-if="result.allergyLine" class="allergy-line">{{ result.allergyLine }}</p>
        <p v-if="result.dish" class="dish">{{ result.dish }}</p>
        <p v-if="result.score !== null" class="score"><span v-if="!result.served">Best try: </span>
          <strong>{{ result.score }}</strong> out of 10
          <span class="pass">(the pass mark is {{ result.passScore }})</span></p>
        <p class="why">{{ result.why }}</p>
        <ul class="lines">
          <li v-for="line in result.lines" :key="line.who">
            <span class="who">{{ line.who }}</span> <span class="role">{{ line.role }}</span>
            <span class="text">{{ line.text }}</span>
          </li>
        </ul>
        <p v-if="result.served" class="points">+{{ result.points }} points on the leaderboard</p>
        <div class="actions">
          <button type="button" class="big cook" @click="newRound">Cook again</button>
          <NuxtLink to="/games/kitchen/leaderboard" class="big board-link">See the leaderboard</NuxtLink>
        </div>
      </section>

      <section v-if="caption && phase !== 'pick' && !result" :key="caption.text" class="card caption" aria-live="polite">
        <p class="who">{{ caption.who }}</p>
        <p class="line">{{ caption.text }}</p>
      </section>
    </template>
  </div>
</template>

<style scoped>
.kitchen {
  --ink: #2b1a1f;
  --cream: #fff4e0;
  --tomato: #e2412e;
  --sun: #ffc83d;
  --teal: #2e9188;
  --lime: #b9e34a;
  position: relative;
  height: 100%;
  overflow: hidden;
  background: #2a1a1a;
  color: var(--ink);
  font-family: var(--text);
}
.view { position: absolute; inset: 0; width: 100%; height: 100%; display: block; outline: none; }
.status { position: absolute; top: 1rem; left: 1rem; margin: 0; padding: 0.6rem 1rem; border-radius: 14px;
  background: rgb(0 0 0 / 0.65); color: #fff; font-weight: 700; }
.bad { background: #8a1f1f; }

/* chunky cartoon cards: a thick ink outline and a solid drop under them, like stickers */
.card { position: absolute; background: var(--cream); border: 3px solid var(--ink); border-radius: 22px;
  box-shadow: 0 6px 0 var(--ink); }
h2, h3 { font-family: var(--display); color: var(--ink); margin: 0; letter-spacing: 0.01em; }
h2 { font-size: 2.1rem; line-height: 1; }
h3 { font-size: 1.35rem; }

.left { position: absolute; top: 1.2rem; left: 1.2rem; width: 360px; display: grid; gap: 1rem; }
.left .card { position: static; padding: 1rem 1.2rem; }
.intro h2 { color: var(--tomato); font-size: 2.6rem; }
.intro p { margin: 0.4rem 0 0; font-size: 1rem; line-height: 1.4; }
.allergies .chips { display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0.6rem 0 0.7rem; }
.other { display: grid; gap: 0.25rem; font-weight: 700; font-size: 0.95rem; }

input { font: inherit; padding: 0.45rem 0.7rem; border: 2px solid var(--ink); border-radius: 12px; background: #fff;
  color: var(--ink); }
input:focus-visible, button:focus-visible { outline: 3px solid var(--teal); outline-offset: 2px; }

button { font: inherit; cursor: pointer; color: var(--ink); }
button:disabled { cursor: not-allowed; opacity: 0.5; }
.chip { border: 2px solid var(--ink); border-radius: 999px; background: #fff; padding: 0.2rem 0.7rem; font-weight: 700;
  font-size: 0.92rem; transition: transform 600ms var(--spring), background-color 120ms; }
.chip:hover:not(:disabled) { transform: scale(1.08); }
.chip[aria-pressed='true'] { background: var(--tomato); color: #fff; }
.chip.on { background: var(--sun); }
.chip.on.own { background: var(--lime); }

.fridge { top: 1rem; left: 1rem; bottom: 8.6rem; width: 600px; display: flex; flex-direction: column;
  padding: 1rem 1.1rem 0.8rem; background: #f2fbff; }
.fridge-head { display: flex; align-items: center; justify-content: space-between; gap: 1rem; }
.close { border: 2px solid var(--ink); border-radius: 999px; background: #fff; padding: 0.35rem 0.9rem;
  font-weight: 700; }
.shelves { overflow-y: auto; margin-top: 0.6rem; padding-right: 0.3rem; }
.shelf { margin-bottom: 0.8rem; }
.shelf h3 { font-size: 1.15rem; color: var(--teal); margin-bottom: 0.35rem; }
.items { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(3, 1fr); gap: 0.5rem; }
.item { width: 100%; height: 100%; text-align: left; display: grid; gap: 0.1rem; padding: 0.55rem 0.7rem;
  background: #fff; border: 2.5px solid var(--ink); border-radius: 16px; box-shadow: 0 4px 0 var(--ink);
  transition: transform 600ms var(--spring), box-shadow 120ms, background-color 120ms; }
.item:hover:not(:disabled) { transform: translateY(-3px) scale(1.04); }
.item:active:not(:disabled) { transform: translateY(2px) scale(0.97); box-shadow: 0 2px 0 var(--ink); }
.item[aria-pressed='true'] { background: var(--sun); }
.item.clash { border-color: var(--tomato); }
.item.pop { animation: pick 600ms var(--spring); }
@keyframes pick { from { transform: scale(0.85); } to { transform: scale(1); } }
.name { font-weight: 800; font-size: 1rem; line-height: 1.2; text-transform: capitalize; }
.qty { font-size: 0.85rem; color: #6b5458; }
.tags { display: flex; flex-wrap: wrap; gap: 0.2rem; margin-top: 0.15rem; }
.tag { font-size: 0.72rem; font-weight: 700; padding: 0 0.4rem; border-radius: 999px; background: #efe4ea; }
.tag.hit { background: var(--tomato); color: #fff; }
.add { display: flex; align-items: end; gap: 0.5rem; padding: 0.4rem 0 0.2rem; }
.add label { flex: 1; display: grid; gap: 0.25rem; font-weight: 700; font-size: 0.95rem; }
.small { border: 2px solid var(--ink); border-radius: 12px; background: var(--teal); color: #fff; font-weight: 800;
  padding: 0.45rem 1rem; }

.bar { left: 50%; bottom: 1.2rem; transform: translateX(-50%); width: min(1240px, calc(100% - 2.4rem));
  display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 1rem; padding: 0.8rem 1rem; }
.big { border: 3px solid var(--ink); border-radius: 18px; padding: 0.7rem 1.4rem; font-family: var(--display);
  font-size: 1.7rem; font-weight: 800; box-shadow: 0 5px 0 var(--ink); transition: transform 600ms var(--spring); }
.big:hover:not(:disabled) { transform: translateY(-2px) scale(1.04); }
.big:active:not(:disabled) { transform: translateY(3px) scale(0.97); box-shadow: 0 2px 0 var(--ink); }
.fridge-button { background: #7fd6e8; }
.cook { background: var(--tomato); color: #fff; min-width: 9rem; }
.basket { min-width: 0; }
.count { margin: 0 0 0.3rem; font-weight: 700; }
.picked { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 0.35rem; max-height: 4.6rem;
  overflow-y: auto; }
.notice-line { grid-column: 1 / -1; margin: 0; color: #a3221a; font-weight: 700; }

/* top right, over the back wall: clear of Rocco in the station shot and of the judges in the wide shot */
.progress { right: 1.2rem; top: 1.2rem; width: min(620px, calc(100% - 2.4rem)); padding: 1rem 1.4rem; }
.progress h2 { color: var(--tomato); }
.stages { list-style: none; margin: 0.7rem 0 0; padding: 0; display: grid; grid-template-columns: repeat(3, 1fr);
  gap: 0.4rem; }
.stages li { font-size: 0.82rem; font-weight: 700; line-height: 1.25; padding: 0.4rem 0.5rem; border-radius: 12px;
  border: 2px solid var(--ink); background: #fff; opacity: 0.55; }
.stages li.done { background: var(--lime); opacity: 1; }
.stages li.now { background: var(--sun); opacity: 1; animation: pick 900ms var(--spring) infinite alternate; }
.progress .fast { margin-top: 0.7rem; }
.progress .fast[aria-pressed="true"] { background: var(--sun); }
/* the end of the round: big, kind and clear, beside the wide shot of the whole cast */
.result-card { right: 1.2rem; top: 1.2rem; width: min(640px, calc(100% - 2.4rem)); padding: 1.1rem 1.4rem 1.2rem;
  animation: pick 600ms var(--spring); }
.result-card h2 { font-size: 2.6rem; color: var(--teal); }
.result-card.served h2 { color: var(--tomato); }
.result-card .dish { margin: 0.2rem 0 0; font-family: var(--display); font-size: 1.6rem; }
/* the allergy line: the first thing to read on the card whenever an allergy was declared */
.result-card .allergy-line { margin: 0.45rem 0 0.2rem; padding: 0.45rem 0.7rem; border: 2px solid var(--ink);
  border-radius: 12px; background: var(--lime); font-weight: 800; font-size: 1.05rem; line-height: 1.3; }
.result-card .score { margin: 0.3rem 0 0; font-size: 1.2rem; }
.result-card .score strong { font-family: var(--display); font-size: 2.4rem; color: var(--tomato); }
.result-card .pass { color: #6b5458; font-size: 0.95rem; }
.result-card .why { margin: 0.5rem 0 0.6rem; font-size: 1.05rem; line-height: 1.4; font-weight: 600; }
.lines { list-style: none; margin: 0; padding: 0; display: grid; gap: 0.45rem; }
.lines li { background: #fff; border: 2px solid var(--ink); border-radius: 14px; padding: 0.4rem 0.7rem; }
.lines .who { font-weight: 800; }
.lines .role { color: #6b5458; font-size: 0.85rem; }
.lines .text { display: block; font-size: 0.98rem; line-height: 1.35; }
.points { margin: 0.6rem 0 0; font-weight: 800; color: var(--teal); }
.actions { display: flex; gap: 0.8rem; margin-top: 0.8rem; flex-wrap: wrap; }
.board-link { background: var(--sun); color: var(--ink); text-decoration: none; display: inline-block; }
/* the show's caption: who is doing what, big enough to read across the room */
.caption { left: 50%; bottom: 1.4rem; transform: translateX(-50%); width: min(1100px, calc(100% - 2.4rem));
  padding: 0.8rem 1.4rem; animation: pick 600ms var(--spring); }
.caption .who { margin: 0; font-family: var(--display); font-size: 1.5rem; color: var(--tomato); line-height: 1.1; }
.caption .line { margin: 0.2rem 0 0; font-size: 1.35rem; font-weight: 700; line-height: 1.3; }
</style>
