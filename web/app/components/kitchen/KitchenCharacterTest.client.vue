<script setup lang="ts">
// One Fridge Wars character in the engine, as the game loads it (merged at export): ?who=chef (the default),
// nutritionist, critic or inspector. Playwright drives it through window.__kitchenChar.
import type { KitchenCharacterTest } from '~/kitchen/characterTest'
import { CAST, castUrl } from '~/kitchen/cast'

const route = useRoute()
const who = (CAST as readonly string[]).includes(String(route.query.who)) ? String(route.query.who) : 'chef'
const canvas = ref<HTMLCanvasElement | null>(null)
const loading = ref(true)
const failure = ref('')
let test: KitchenCharacterTest | null = null

onMounted(async () => {
  try {
    const { KitchenCharacterTest } = await import('~/kitchen/characterTest')
    test = new KitchenCharacterTest(canvas.value!, castUrl('merged', who))
    await test.ready
    ;(window as unknown as { __kitchenChar: unknown }).__kitchenChar = {
      setExpression: (name: string, weight: number) => test?.setExpression(name, weight),
      raiseArm: (side: 'L' | 'R', angle: number) => test?.raiseArm(side, angle),
      frame: (kind: 'body' | 'face') => test?.frame(kind),
      report: () => test?.report(),
      ready: true,
    }
  } catch (error) {
    failure.value = error instanceof Error ? error.message : String(error)
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => test?.dispose())
</script>

<template>
  <div class="char">
    <canvas ref="canvas" class="view" :aria-label="`Fridge Wars character: ${who}`" />
    <p v-if="loading" class="status" role="status">Loading the character…</p>
    <p v-else-if="failure" class="status bad" role="alert">{{ failure }}</p>
  </div>
</template>

<style scoped>
.char { position: fixed; inset: 0; background: #3a2935; }
.view { width: 100%; height: 100%; display: block; outline: none; }
.status { position: absolute; top: 1rem; left: 1rem; margin: 0; padding: 0.5rem 0.8rem; border-radius: 0.6rem;
  background: rgb(0 0 0 / 0.6); color: #fff; font: 600 0.95rem system-ui, sans-serif; }
.bad { background: #8a1f1f; }
</style>
