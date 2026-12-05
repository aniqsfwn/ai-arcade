<script setup lang="ts">
import type { ApiFailure } from '~/composables/useApi'
import type { GameView } from '~/game/types'
import { BUILT_ROOMS } from '~/game/settings'

useHead({ title: 'Midnight Mansion · AI Arcade' })

const { latestOpenCase, newCase, bridge } = useMystery()
const view = ref<GameView | null>(null)
const failure = ref('')
const starting = ref(true)
// A case set in a room the 3D house does not have yet (made before this version) cannot be played here.
const outsideTheHouse = computed(() => view.value && view.value.status === 'investigating' && !BUILT_ROOMS.includes(view.value.murder_room))

// The game fills exactly what the site header leaves of the window, and the page itself never scrolls (a scrollbar
// beside the game came from a header a pixel taller than the old fixed estimate).
const gameHeight = ref('')
function fit() {
  const header = document.querySelector('.masthead')
  const top = header ? header.getBoundingClientRect().bottom : 72
  gameHeight.value = `${Math.max(480, Math.floor(window.innerHeight - top))}px`
}
onMounted(() => {
  fit()
  window.addEventListener('resize', fit)
  document.documentElement.classList.add('game-page')
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', fit)
  document.documentElement.classList.remove('game-page')
})

onMounted(async () => {
  try {
    view.value = (await latestOpenCase()) ?? (await newCase())
  } catch (error) {
    failure.value = (error as ApiFailure).message
  } finally {
    starting.value = false
  }
})

async function takeNewCase() {
  starting.value = true
  failure.value = ''
  try {
    view.value = await newCase()
  } catch (error) {
    failure.value = (error as ApiFailure).message
  } finally {
    starting.value = false
  }
}

const gameBridge = bridge(() => view.value!.id)
</script>

<template>
  <section class="mystery" :style="gameHeight ? { '--game-height': gameHeight } : undefined">
    <h1 class="visually-hidden">Midnight Mansion</h1>
    <NuxtLink class="board-link" to="/games/mystery/leaderboard">Leaderboard</NuxtLink>
    <p v-if="starting" class="muted" role="status">Opening your case…</p>
    <div v-else-if="failure" class="notice bad" role="alert">
      {{ failure }} <button class="button quiet" type="button" @click="$router.go(0)">Try again</button>
    </div>
    <div v-else-if="outsideTheHouse" class="notice" role="status">
      <p>Your open case took place in the {{ view!.murder_room.replaceAll('_', ' ') }}, a part of Hale House that is not
        built yet. It stays in your list; start a new case to play in the house as it is now.</p>
      <button class="button" type="button" @click="takeNewCase">Start a new case</button>
    </div>
    <MysteryGame v-else-if="view" :key="view.id" :view="view" :bridge="gameBridge" @game="view = $event" @new-case="takeNewCase" />
  </section>
</template>

<style>
html.game-page,
html.game-page body {
  overflow: hidden;
}
</style>

<style scoped>
.mystery {
  margin: calc(-1 * clamp(1rem, 4vw, 3rem));
}

.notice {
  margin: clamp(1rem, 4vw, 3rem);
  max-width: 44rem;
}

/* The way to the board, out of the game's way in the top corner of the house's frame. */
.board-link {
  position: absolute;
  right: 1rem;
  bottom: 0.75rem;
  z-index: 5;
  font-size: 0.85rem;
  color: rgba(232, 226, 214, 0.75);
}
</style>
