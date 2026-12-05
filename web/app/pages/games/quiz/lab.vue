<script setup lang="ts">
// Quiz Showdown character lab (development only): one character in the engine, with its expressions, views and
// eye direction. Not part of the game: it answers 404 in a production build unless NUXT_PUBLIC_DEV_TOOLS=true.
// Playwright drives it through window.__quizLab; ?bare hides the controls for screenshots.
import type { QuizCharacterLab, View } from '~/quiz/characterLab'

definePageMeta({ layout: false })
const config = useRuntimeConfig()
if (!import.meta.dev && !config.public.devTools) throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })
useHead({ title: 'Quiz Showdown · character lab' })

const route = useRoute()
const canvas = ref<HTMLCanvasElement | null>(null)
const bare = route.query.bare !== undefined
const character = typeof route.query.character === 'string' && /^[a-z]{2,16}$/.test(route.query.character) ? route.query.character : 'pip'
const views: View[] = ['face', 'face_three_quarter', 'body', 'body_three_quarter', 'podium_wide', 'podium_question', 'lineup', 'lineup_three_quarter']
const expressions = ref<string[]>([])
const current = ref('neutral')
let lab: QuizCharacterLab | null = null

onMounted(async () => {
  const { QuizCharacterLab } = await import('~/quiz/characterLab')
  lab = new QuizCharacterLab(canvas.value!, character)
  ;(window as unknown as { __quizLab: QuizCharacterLab }).__quizLab = lab
  await lab.ready
  expressions.value = Object.keys(lab.sheet?.expressions ?? {})
})
onBeforeUnmount(() => lab?.dispose())

function express(name: string) {
  current.value = name
  lab?.setExpression(name)
}
</script>

<template>
  <div class="lab">
    <canvas ref="canvas" class="view" aria-label="Character lab" />
    <aside v-if="!bare" class="controls">
      <fieldset><legend>View</legend>
        <button v-for="v in views" :key="v" type="button" @click="lab?.setView(v)">{{ v.replaceAll('_', ' ') }}</button>
      </fieldset>
      <fieldset><legend>Expression</legend>
        <button v-for="e in expressions" :key="e" type="button" :aria-pressed="current === e" @click="express(e)">{{ e }}</button>
      </fieldset>
      <fieldset><legend>Look</legend>
        <button v-for="l in ['camera', 'left', 'right', 'up', 'down', 'ahead'] as const" :key="l" type="button" @click="lab?.lookAt(l)">{{ l }}</button>
      </fieldset>
    </aside>
  </div>
</template>

<style scoped>
.lab {
  position: fixed;
  inset: 0;
  background: #120b2e;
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
  max-width: 22rem;
}

fieldset {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem;
  border: 1px solid rgba(255, 255, 255, 0.15);
  padding: 0.3rem 0.4rem;
}

legend {
  font-size: 0.8rem;
  opacity: 0.7;
}

button {
  font: inherit;
  font-size: 0.8rem;
  padding: 0.15rem 0.5rem;
  background: #2a2740;
  color: #f4f7ff;
  border: 1px solid #3a3656;
  border-radius: 4px;
}

button[aria-pressed='true'] {
  border-color: #2de2ff;
}
</style>
