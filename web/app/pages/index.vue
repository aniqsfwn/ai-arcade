<script setup lang="ts">
useHead({ title: 'Choose a game · AI Arcade' })
const { player } = useSession()
</script>

<template>
  <div class="picker">
    <h1 class="welcome">Good evening, {{ player?.username }}. Pick a window.</h1>
    <ArcadeFacade :lit="true" />
  </div>
</template>

<style scoped>
.picker {
  max-width: 76rem;
  margin: 0 auto;
}

.welcome {
  font-size: var(--step-3);
  margin-bottom: 2rem;
}
</style>
