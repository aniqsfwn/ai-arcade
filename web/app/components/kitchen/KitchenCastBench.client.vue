<script setup lang="ts">
// Fridge Wars cast bench (development only): the four characters as built (?set=split) or merged at export
// (?set=merged, the default). Playwright drives it through window.__kitchenCast.
import type { KitchenCastBench } from '~/kitchen/castBench'
import type { CastSet } from '~/kitchen/cast'

const route = useRoute()
const set: CastSet = route.query.set === 'split' ? 'split' : 'merged'
const canvas = ref<HTMLCanvasElement | null>(null)
const loading = ref(true)
const failure = ref('')
let bench: KitchenCastBench | null = null

onMounted(async () => {
  try {
    const { KitchenCastBench } = await import('~/kitchen/castBench')
    bench = new KitchenCastBench(canvas.value!, set)
    await bench.ready
    ;(window as unknown as { __kitchenCast: unknown }).__kitchenCast = {
      measure: (seconds: number) => bench?.measure(seconds),
      ready: true,
    }
  } catch (error) {
    failure.value = error instanceof Error ? error.message : String(error)
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => bench?.dispose())
</script>

<template>
  <div class="bench">
    <canvas ref="canvas" class="view" :aria-label="`The Fridge Wars cast, ${set}`" />
    <p v-if="loading" class="status" role="status">Loading the cast…</p>
    <p v-else-if="failure" class="status bad" role="alert">{{ failure }}</p>
  </div>
</template>

<style scoped>
.bench { position: fixed; inset: 0; background: #3a2935; }
.view { width: 100%; height: 100%; display: block; outline: none; }
.status { position: absolute; top: 1rem; left: 1rem; margin: 0; padding: 0.5rem 0.8rem; border-radius: 0.6rem;
  background: rgb(0 0 0 / 0.6); color: #fff; font: 600 0.95rem system-ui, sans-serif; }
.bad { background: #8a1f1f; }
</style>
