<script setup lang="ts">
// Character lab (development only): the production butler under review cameras. Hidden unless the server runs with
// NUXT_PUBLIC_DEV_TOOLS=true. Playwright drives it through window.__lab.
import type { CharacterLab, View } from '~/game/lab'

definePageMeta({ layout: false })
const config = useRuntimeConfig()
if (!config.public.devTools) throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })
useHead({ title: 'Character lab' })

const canvas = ref<HTMLCanvasElement | null>(null)
const views = ['front', 'side', 'back', 'three_quarter_front', 'three_quarter_back', 'waist_up', 'head', 'head_side', 'hands', 'wide'] as const
const clips = ['idle', 'listen', 'walk', 'talk', 'turn_left', 'turn_right', 'reach'] as const
const moods = ['neutral', 'warm', 'wary', 'nervous', 'hostile', 'frightened'] as const
const debug = ref(false)
const bare = useRoute().query.bare !== undefined // screenshots: the picture only
let lab: CharacterLab | null = null

onMounted(async () => {
  const { CharacterLab } = await import('~/game/lab')
  lab = new CharacterLab(canvas.value!)
  await lab.start()
  ;(window as any).__lab = lab
})
onBeforeUnmount(() => lab?.dispose())

function toggleDebug() {
  debug.value = !debug.value
  lab?.setDebug(debug.value)
}
</script>

<template>
  <div class="lab">
    <canvas ref="canvas" class="view" aria-label="Character lab" />
    <aside v-if="!bare" class="controls">
      <fieldset><legend>View</legend>
        <button v-for="v in views" :key="v" type="button" @click="lab?.setView(v as View)">{{ v.replaceAll('_', ' ') }}</button>
      </fieldset>
      <fieldset><legend>Clip</legend>
        <button v-for="c in clips" :key="c" type="button" @click="lab?.play(c)">{{ c.replace('_', ' ') }}</button>
      </fieldset>
      <fieldset><legend>Mood</legend>
        <button v-for="m in moods" :key="m" type="button" @click="lab?.mood(m)">{{ m }}</button>
      </fieldset>
      <fieldset><legend>Look</legend>
        <button v-for="l in ['camera', 'left', 'right', 'up', 'down', 'none'] as const" :key="l" type="button" @click="lab?.lookAt(l)">{{ l }}</button>
      </fieldset>
      <fieldset><legend>Act</legend>
        <button type="button" @click="lab?.turn(90)">turn 90</button>
        <button type="button" @click="lab?.turn(180)">turn 180</button>
        <button type="button" @click="lab?.walk([0, -3], [0, 1.5])">walk here</button>
        <button type="button" @click="lab?.speak('Good evening, Detective. I was below stairs all evening.')">speak</button>
        <button type="button" @click="lab?.react()">surprise</button>
        <button type="button" @click="lab?.reset()">reset</button>
        <button type="button" :aria-pressed="debug" @click="toggleDebug">skeleton</button>
      </fieldset>
    </aside>
  </div>
</template>

<style scoped>
.lab {
  position: fixed;
  inset: 0;
  background: #222;
}

.view {
  width: 100%;
  height: 100%;
  display: block;
}

.controls {
  position: absolute;
  top: 0.5rem;
  left: 0.5rem;
  display: grid;
  gap: 0.3rem;
  max-width: 34rem;
  font: 12px/1.3 system-ui, sans-serif;
  opacity: 0.9;
}

.controls fieldset {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem;
  margin: 0;
  padding: 0.25rem 0.4rem;
  border: 1px solid #555;
  background: rgba(0, 0, 0, 0.55);
  color: #ddd;
}

.controls button {
  font: inherit;
  padding: 0.15rem 0.4rem;
}
</style>
