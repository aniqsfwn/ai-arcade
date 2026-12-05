<script setup lang="ts">
// Evidence gallery (development only): every weapon and trace prop, made by the game's own code. Hidden unless the
// server runs with NUXT_PUBLIC_DEV_TOOLS=true. Playwright drives it through window.__evidence.
import type { EvidenceLab, EvidenceView } from '~/game/evidenceLab'

definePageMeta({ layout: false })
const config = useRuntimeConfig()
if (!config.public.devTools) throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })
useHead({ title: 'Evidence gallery' })

const canvas = ref<HTMLCanvasElement | null>(null)
const bare = useRoute().query.bare !== undefined
let lab: EvidenceLab | null = null

onMounted(async () => {
  const { EvidenceLab } = await import('~/game/evidenceLab')
  lab = new EvidenceLab(canvas.value!)
  await lab.start()
  ;(window as any).__evidence = lab
})
onBeforeUnmount(() => lab?.dispose())
</script>

<template>
  <div class="lab">
    <canvas ref="canvas" class="view" aria-label="Evidence gallery" />
    <nav v-if="!bare" class="controls" aria-label="Views">
      <button v-for="v in ['weapons', 'traces'] as EvidenceView[]" :key="v" type="button" @click="lab?.setView(v)">{{ v }}</button>
    </nav>
  </div>
</template>

<style scoped>
.lab {
  position: fixed;
  inset: 0;
  background: #141210;
}

.view {
  width: 100%;
  height: 100%;
  display: block;
}

.controls {
  position: absolute;
  top: 1rem;
  left: 1rem;
  display: flex;
  gap: 0.5rem;
}

.controls button {
  min-height: 44px;
  padding: 0 1rem;
}
</style>
