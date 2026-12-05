<script setup lang="ts">
// Quiz Showdown: the studio (Babylon.js, web/app/quiz/studio.ts) under the site's own header, with the show over it
// (components/quiz/QuizShow.vue): the start panel, the question card and answers, the host's lines, the reveal and
// the scores. The quiz service decides the rounds, the timing and the points; the page shows them.
// Playwright reaches the studio through window.__quizStudio.
import type { QuizStudio } from '~/quiz/studio'

useHead({ title: 'Quiz Showdown · AI Arcade' })

const section = ref<HTMLElement | null>(null)
const canvas = ref<HTMLCanvasElement | null>(null)
const height = ref<string | null>(null)
const studio = shallowRef<QuizStudio | null>(null)
const failure = ref<string | null>(null)

function fit() {
  if (!section.value) return
  height.value = `${Math.max(360, window.innerHeight - section.value.getBoundingClientRect().top)}px`
}

onMounted(async () => {
  document.documentElement.classList.add('game-page')
  fit()
  window.addEventListener('resize', fit)
  try {
    const { QuizStudio } = await import('~/quiz/studio')
    await nextTick()
    const created = new QuizStudio(canvas.value!)
    ;(window as unknown as { __quizStudio: QuizStudio }).__quizStudio = created
    await created.ready
    studio.value = created
  } catch (e) {
    failure.value = 'The studio could not be loaded.'
    console.error(e)
  }
})

onBeforeUnmount(() => {
  document.documentElement.classList.remove('game-page')
  window.removeEventListener('resize', fit)
  studio.value?.dispose()
})

watch(height, () => nextTick(() => studio.value?.engine.resize()))
</script>

<template>
  <section ref="section" class="quiz" :style="height ? { height } : undefined">
    <h1 class="visually-hidden">Quiz Showdown</h1>
    <canvas ref="canvas" class="view" aria-label="The Quiz Showdown studio" />
    <p v-if="!studio && !failure" class="status muted" role="status">Opening the studio…</p>
    <div v-if="failure" class="status notice bad" role="alert">{{ failure }}</div>
    <QuizShow v-if="studio" :studio="studio" />
  </section>
</template>

<style>
html.game-page,
html.game-page body {
  overflow: hidden;
}
</style>

<style scoped>
.quiz {
  position: relative;
  margin: calc(-1 * clamp(1rem, 4vw, 3rem));
  margin-bottom: 0;
  min-height: 360px;
  background: #120b2e;
}

.view {
  display: block;
  width: 100%;
  height: 100%;
  outline: none;
}

.status {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
}
</style>
