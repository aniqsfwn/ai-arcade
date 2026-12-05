<script setup lang="ts">
// Fridge Wars: the studio in 3D, the fridge, the allergy declaration and Cook (step 1 of the playable round).
useHead({ title: 'Fridge Wars · AI Arcade' })

// The game fills exactly what the site header leaves of the window, and the page itself never scrolls.
const gameHeight = ref('')
function fit() {
  const header = document.querySelector('.masthead')
  const top = header ? header.getBoundingClientRect().bottom : 72
  gameHeight.value = `${Math.max(560, Math.floor(window.innerHeight - top))}px`
}
onMounted(() => {
  fit()
  window.addEventListener('resize', fit)
  document.documentElement.classList.add('kitchen-page')
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', fit)
  document.documentElement.classList.remove('kitchen-page')
})
</script>

<template>
  <section class="kitchen-game" :style="gameHeight ? { height: gameHeight } : undefined">
    <h1 class="visually-hidden">Fridge Wars</h1>
    <KitchenGame />
  </section>
</template>

<style>
html.kitchen-page,
html.kitchen-page body {
  overflow: hidden;
}
</style>

<style scoped>
.kitchen-game {
  position: relative;
  height: calc(100vh - 72px);
  margin: calc(-1 * clamp(1rem, 4vw, 3rem));   /* the game fills the layout's stage, past its padding */
}
</style>
