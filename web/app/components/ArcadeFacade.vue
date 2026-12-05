<script setup lang="ts">
// The arcade drawn as one building at night. Each game is a window; signed in, the windows light up.
const props = defineProps<{ lit: boolean; decorative?: boolean }>()

const games = [
  { id: 'mystery', name: 'Midnight Mansion', rules: 'Search the house, question the household, and name the killer before dawn.', light: 'moon' },
  { id: 'kitchen', name: 'Fridge Wars', rules: 'Name your leftovers and allergies; a kitchen crew cooks and a critic judges.', light: 'tungsten' },
  { id: 'quiz', name: 'Quiz Showdown', rules: 'Pick the right answer before the clock runs out, against three AI contestants.', light: 'studio' },
]
</script>

<template>
  <div class="building" :class="{ lit: props.lit }" :aria-hidden="props.decorative ? 'true' : undefined">
    <div class="cornice" />
    <div class="windows">
      <article v-for="(game, index) in games" :key="game.id" class="bay" :style="{ '--order': index }">
        <div class="window" :class="game.light">
          <div class="glow" />
          <div class="panes" />
        </div>
        <div v-if="!props.decorative" class="plate">
          <h2>{{ game.name }}</h2>
          <p>{{ game.rules }}</p>
          <NuxtLink class="button" :to="`/games/${game.id}`" :aria-label="`Play ${game.name}`">Play</NuxtLink>
        </div>
      </article>
    </div>
    <div class="steps" />
  </div>
</template>

<style scoped>
.building {
  position: relative;
  padding: 2.5rem clamp(1rem, 3vw, 2.5rem) 0;
  background:
    repeating-linear-gradient(0deg, transparent 0 46px, rgba(0, 0, 0, 0.22) 46px 48px),
    repeating-linear-gradient(90deg, transparent 0 94px, rgba(0, 0, 0, 0.12) 94px 96px),
    linear-gradient(180deg, var(--stone-edge), var(--stone));
  border-radius: 6px 6px 0 0;
  box-shadow: 0 40px 80px -30px rgba(0, 0, 0, 0.8);
}

.cornice {
  position: absolute;
  inset: 0 0 auto;
  height: 14px;
  background: #474e61;
  border-radius: 6px 6px 0 0;
}

.windows {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: clamp(1rem, 3vw, 2.5rem);
}

.bay {
  display: grid;
  gap: 1rem;
  align-content: start;
}

.window {
  position: relative;
  aspect-ratio: 3 / 4;
  border-radius: 999px 999px 4px 4px;
  border: 6px solid #1a1e29;
  background: #080b14;
  overflow: hidden;
}

.glow {
  position: absolute;
  inset: 0;
  opacity: 0;
  transition: opacity 0.6s ease;
}

.moon .glow {
  background: radial-gradient(60% 50% at 30% 70%, var(--candle) 0%, transparent 60%),
    linear-gradient(180deg, #2d4566 0%, var(--moon) 140%);
}

.tungsten .glow {
  background: radial-gradient(80% 70% at 50% 60%, var(--tungsten) 0%, #8a3f0d 90%);
}

.studio .glow {
  background: radial-gradient(70% 60% at 50% 30%, #ffd6ea 0%, var(--studio) 45%, #3a0d26 100%);
}

.panes {
  position: absolute;
  inset: 0;
  background:
    linear-gradient(90deg, transparent calc(50% - 3px), #1a1e29 calc(50% - 3px) calc(50% + 3px), transparent calc(50% + 3px)),
    linear-gradient(180deg, transparent calc(55% - 3px), #1a1e29 calc(55% - 3px) calc(55% + 3px), transparent calc(55% + 3px));
}

.lit .glow {
  animation: switch-on 0.9s ease forwards;
  animation-delay: calc(0.25s + var(--order) * 0.45s);
}

@keyframes switch-on {
  0% { opacity: 0; }
  30% { opacity: 0.7; }
  45% { opacity: 0.25; }
  100% { opacity: 1; }
}

.plate {
  padding-bottom: 2rem;
}

.plate h2 {
  font-size: var(--step-2);
  margin-bottom: 0.25rem;
}

.plate p {
  color: var(--bone-dim);
  max-width: 34ch;
  margin: 0 0 1rem;
}

.steps {
  height: 18px;
  margin: 0 calc(-1 * clamp(1rem, 3vw, 2.5rem));
  background: linear-gradient(180deg, #3b4152, #20242f);
}

@media (max-width: 760px) {
  .windows {
    grid-template-columns: 1fr;
  }

  .bay {
    grid-template-columns: 7rem 1fr;
    align-items: start;
  }
}
</style>
