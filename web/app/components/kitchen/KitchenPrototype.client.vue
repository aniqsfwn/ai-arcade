<script setup lang="ts">
// Fridge Wars phase 2 prototype surface. Playwright drives it through window.__kitchenProto.
import type { KitchenPrototype, ShotName } from '~/kitchen/prototype'

const canvas = ref<HTMLCanvasElement | null>(null)
const loading = ref(true)
const failure = ref('')
const shot = ref<ShotName>('studio')
const doorOpen = ref(true)
let proto: KitchenPrototype | null = null
const shots: { id: ShotName; label: string }[] = [
  { id: 'studio', label: 'Studio' },
  { id: 'station', label: 'Station' },
  { id: 'ingredient', label: 'Ingredient' },
  { id: 'fridge', label: 'Fridge' },
  { id: 'fridge_door', label: 'Fridge door view' },
]

function go(id: ShotName) {
  shot.value = id
  proto?.goTo(id)
}

function toggleDoor() {
  doorOpen.value = !doorOpen.value
  proto?.setDoor(doorOpen.value ? 1 : 0)
}

onMounted(async () => {
  try {
    const { KitchenPrototype } = await import('~/kitchen/prototype')
    proto = new KitchenPrototype(canvas.value!)
    await proto.ready
    ;(window as unknown as { __kitchenProto: unknown }).__kitchenProto = {
      goTo: (id: ShotName, duration = 1.6) => proto?.goTo(id, duration),
      setDoor: (open: number, instant = false) => proto?.setDoor(open, instant),
      stats: () => proto?.stats(),
      ready: true,
    }
  } catch (error) {
    failure.value = error instanceof Error ? error.message : String(error)
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => proto?.dispose())
</script>

<template>
  <div class="proto">
    <canvas ref="canvas" class="view" aria-label="Fridge Wars prototype scene" />
    <p v-if="loading" class="status" role="status">Building the studio…</p>
    <p v-else-if="failure" class="status bad" role="alert">{{ failure }}</p>
    <nav class="shots" aria-label="Camera shots">
      <button v-for="s in shots" :key="s.id" type="button" :aria-pressed="shot === s.id" @click="go(s.id)">
        {{ s.label }}
      </button>
      <button type="button" :aria-pressed="doorOpen" @click="toggleDoor">Fridge door</button>
    </nav>
  </div>
</template>

<style scoped>
.proto {
  position: fixed;
  inset: 0;
  background: #170f14;
}
.view {
  width: 100%;
  height: 100%;
  display: block;
  outline: none;
}
.status {
  position: absolute;
  inset: auto 0 50% 0;
  text-align: center;
  font-family: var(--display);
  font-size: 1.6rem;
}
.bad {
  color: var(--danger);
}
.shots {
  position: absolute;
  left: 50%;
  bottom: 1.2rem;
  transform: translateX(-50%);
  display: flex;
  gap: 0.5rem;
  padding: 0.4rem;
  border-radius: 999px;
  background: rgba(23, 15, 20, 0.72);
}
.shots button {
  min-height: 40px;
  padding: 0.3rem 1rem;
  border: 2px solid #f3ebdd;
  border-radius: 999px;
  background: transparent;
  color: #f3ebdd;
  font: 600 0.95rem var(--text);
  cursor: pointer;
}
.shots button[aria-pressed='true'] {
  background: #e0559b;
  border-color: #e0559b;
}
</style>
