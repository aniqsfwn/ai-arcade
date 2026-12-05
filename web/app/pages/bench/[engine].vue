<script setup lang="ts">
// Engine benchmark (phase 1): the same scene in Babylon.js and TresJS, measured on this machine.
import type { BenchResult } from '~/bench/spec'

const route = useRoute()
const engine = computed(() => String(route.params.engine))
useHead({ title: `Engine benchmark: ${engine.value} · AI Arcade` })

const result = ref<BenchResult | null>(null)
const error = ref('')
const startedAt = ref(0)
const canvas = ref<HTMLCanvasElement | null>(null)
const running = ref(false)

function finish(value: BenchResult) {
  result.value = value
  running.value = false
  ;(window as any).__benchResult = value
}

onMounted(async () => {
  startedAt.value = performance.now()
  running.value = true
  if (engine.value === 'babylon') {
    try {
      const { runBabylon } = await import('~/bench/babylonBench')
      finish(await runBabylon(canvas.value!, startedAt.value))
    } catch (failure) {
      error.value = String(failure)
      running.value = false
    }
  }
})
</script>

<template>
  <section class="bench">
    <h1>Engine benchmark: {{ engine === 'babylon' ? 'Babylon.js' : 'TresJS' }}</h1>
    <p class="muted">A scripted 12-second walk through a test library (2 seconds warm-up, 10 measured) at 1280 × 720.</p>
    <div class="viewport">
      <canvas v-if="engine === 'babylon'" ref="canvas" class="view" width="1280" height="720" />
      <ClientOnly v-else-if="engine === 'tres'">
        <BenchTresBench v-if="startedAt" :started-at="startedAt" @done="finish" />
      </ClientOnly>
      <p v-else class="notice bad">Unknown engine. Use /bench/babylon or /bench/tres.</p>
    </div>
    <p v-if="running" class="muted" role="status">Measuring…</p>
    <p v-if="error" class="notice bad" role="alert">{{ error }}</p>
    <table v-if="result" class="results">
      <tbody>
        <tr v-for="(value, key) in result" :key="key"><th scope="row">{{ key }}</th><td>{{ value }}</td></tr>
      </tbody>
    </table>
  </section>
</template>

<style scoped>
.viewport {
  width: 1280px;
  height: 720px;
  max-width: 100%;
  background: #000;
}

.view,
.viewport :deep(canvas) {
  width: 1280px !important;
  height: 720px !important;
  display: block;
}

.results {
  margin-top: 1rem;
  border-collapse: collapse;
  font-variant-numeric: tabular-nums;
}

.results th {
  text-align: left;
  padding: 0.2rem 1.5rem 0.2rem 0;
  color: var(--bone-dim);
  font-weight: 400;
}
</style>
