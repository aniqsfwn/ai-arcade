<script setup lang="ts">
// Quiz Showdown's leaderboard: the gateway's board for the quiz (GET /api/leaderboard/quiz, signed-in only), ranked by
// total points over finished games, then games finished. Players are shown by username and public Game ID only.
import type { ApiFailure } from '~/composables/useApi'

useHead({ title: 'Quiz Showdown leaderboard · AI Arcade' })

interface Row { rank: number, username: string, game_id: string, points: number, games_finished: number, shows_won: number }
interface Board { game: string, rule: string, top: Row[], me: Row | null, players: number, cached_seconds: number }

const { call } = useApi()
const board = ref<Board | null>(null)
const failure = ref<string | null>(null)
const loading = ref(true)

async function load() {
  loading.value = true
  failure.value = null
  try {
    board.value = await call<Board>('leaderboard/quiz')
  } catch (error) {
    failure.value = (error as ApiFailure).message
  } finally {
    loading.value = false
  }
}

const meInTop = computed(() => !!board.value?.me && board.value.top.some((r) => r.game_id === board.value!.me!.game_id))

onMounted(load)
</script>

<template>
  <section class="leaderboard" aria-labelledby="quiz-board-title">
    <h1 id="quiz-board-title">Quiz Showdown leaderboard</h1>
    <p v-if="board" class="muted">{{ board.rule }} {{ board.players }} {{ board.players === 1 ? 'player' : 'players' }}.</p>
    <p v-if="loading" class="muted" role="status">Loading the board…</p>
    <div v-else-if="failure" class="notice bad" role="alert">
      {{ failure }} <button class="button quiet" type="button" @click="load">Try again</button>
    </div>
    <template v-else-if="board">
      <p v-if="!board.top.length">No finished shows yet. Be the first on the board.</p>
      <table v-else>
        <caption class="visually-hidden">Top players by total points</caption>
        <thead>
          <tr><th scope="col">Rank</th><th scope="col">Player</th><th scope="col">Points</th>
            <th scope="col">Shows finished</th><th scope="col">Shows won</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in board.top" :key="row.game_id" :class="{ me: row.game_id === board.me?.game_id }"
            :aria-current="row.game_id === board.me?.game_id ? 'true' : undefined">
            <td>{{ row.rank }}</td>
            <td><span class="name">{{ row.username }}</span> <span class="game-id muted">{{ row.game_id }}</span>
              <span v-if="row.game_id === board.me?.game_id" class="you">(you)</span></td>
            <td class="num">{{ row.points }}</td>
            <td class="num">{{ row.games_finished }}</td>
            <td class="num">{{ row.shows_won }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="board.me && !meInTop" class="mine">Your place: <strong>{{ board.me.rank }}</strong> with
        {{ board.me.points }} points from {{ board.me.games_finished }} finished
        {{ board.me.games_finished === 1 ? 'show' : 'shows' }}.</p>
      <p v-else-if="!board.me" class="muted">Finish a show to join the board.</p>
      <p class="muted small">The board refreshes at least every {{ board.cached_seconds }} seconds.</p>
    </template>
    <p class="links">
      <NuxtLink class="button" to="/games/quiz">Play Quiz Showdown</NuxtLink>
    </p>
  </section>
</template>

<style scoped>
.leaderboard {
  max-width: 52rem;
}

h1 {
  font-size: var(--step-4);
}

table {
  width: 100%;
  border-collapse: collapse;
  margin-top: 1rem;
}

th,
td {
  text-align: left;
  padding: 0.55rem 0.6rem;
  border-bottom: 1px solid rgba(232, 226, 214, 0.1);
}

th {
  font-size: 0.9rem;
  opacity: 0.8;
}

.num {
  font-variant-numeric: tabular-nums;
}

tr.me {
  background: rgba(255, 194, 61, 0.1);
}

.name {
  font-weight: 700;
}

.game-id {
  font-size: 0.85rem;
}

.you {
  color: #ffc23d;
  font-weight: 700;
}

.small {
  font-size: 0.85rem;
}

.links {
  margin-top: 1.5rem;
}
</style>
