<script setup lang="ts">
const { player, signOut } = useSession()
const route = useRoute()
const inGame = computed(() => route.path.startsWith('/games/') || route.path.startsWith('/bench/'))
</script>

<template>
  <div class="shell">
    <header class="masthead">
      <NuxtLink to="/" class="wordmark" aria-label="AI Arcade, back to the games">AI Arcade</NuxtLink>
      <NuxtLink v-if="player && inGame" to="/" class="back">Back to games</NuxtLink>
      <div v-if="player" class="who">
        <span class="name">{{ player.username }}</span>
        <span class="game-id muted" title="Your Game ID, shown on leaderboards">{{ player.id }}</span>
        <button class="button quiet" type="button" @click="signOut()">Sign out</button>
      </div>
    </header>
    <main class="stage">
      <slot />
    </main>
  </div>
</template>

<style scoped>
.shell {
  min-height: 100vh;
  display: grid;
  grid-template-rows: auto 1fr;
}

.masthead {
  display: flex;
  align-items: center;
  gap: 1.5rem;
  padding: 1rem clamp(1rem, 4vw, 3rem);
  border-bottom: 1px solid rgba(232, 226, 214, 0.08);
}

.wordmark {
  font-family: var(--display);
  font-weight: 800;
  font-size: var(--step-2);
  letter-spacing: 0.04em;
  text-decoration: none;
  color: var(--bone);
}

.back {
  font-weight: 600;
}

.who {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 1rem;
}

.name {
  font-weight: 700;
}

.game-id {
  font-variant-numeric: tabular-nums;
}

.stage {
  padding: clamp(1rem, 4vw, 3rem);
}

@media (max-width: 640px) {
  .game-id {
    display: none;
  }
}
</style>
