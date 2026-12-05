<script setup lang="ts">
// Fridge Wars' leaderboard: the gateway's board for the kitchen (GET /api/leaderboard/kitchen, signed-in only),
// ranked by the total of the critic's scores for served dishes, then the fewest redos on them. Players are shown by
// username and public Game ID only, never an email.
import type { ApiFailure } from '~/composables/useApi'

useHead({ title: 'Fridge Wars leaderboard · AI Arcade' })

interface Row {
  rank: number
  username: string
  game_id: string
  critic_total: number
  redos: number
  dishes_served: number
  games_finished: number
}
interface Board { game: string, rule: string, top: Row[], me: Row | null, players: number, cached_seconds: number }

const { call } = useApi()
const { player } = useSession()
const board = ref<Board | null>(null)
const failure = ref<string | null>(null)
const loading = ref(true)

async function load() {
  loading.value = true
  failure.value = null
  try {
    board.value = await call<Board>('leaderboard/kitchen')
  } catch (error) {
    failure.value = (error as ApiFailure).message
  } finally {
    loading.value = false
  }
}

const meInTop = computed(() => !!board.value?.me && board.value.top.some((r) => r.game_id === board.value!.me!.game_id))
const isMe = (row: Row) => row.game_id === player.value?.id

onMounted(load)
</script>

<template>
  <section class="board" aria-labelledby="kitchen-board-title">
    <header class="head">
      <h1 id="kitchen-board-title">Fridge Wars leaderboard</h1>
      <NuxtLink to="/games/kitchen" class="cook">Cook a dish</NuxtLink>
    </header>
    <p v-if="board" class="rule">{{ board.rule }} {{ board.players }} {{ board.players === 1 ? 'player' : 'players' }}.</p>
    <p v-if="loading" class="rule" role="status">Loading the board…</p>
    <div v-else-if="failure" class="card" role="alert">
      {{ failure }} <button class="small" type="button" @click="load">Try again</button>
    </div>
    <template v-else-if="board">
      <p v-if="!board.top.length" class="card">No dishes served yet. Be the first on the board.</p>
      <table v-else class="card">
        <caption class="visually-hidden">Top players by the critic's total for served dishes</caption>
        <thead>
          <tr><th scope="col">Rank</th><th scope="col">Player</th><th scope="col">Critic's total</th>
            <th scope="col">Dishes served</th><th scope="col">Redos</th><th scope="col">Rounds</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in board.top" :key="row.game_id" :class="{ me: isMe(row) }">
            <td class="rank">{{ row.rank }}</td>
            <td><strong>{{ row.username }}</strong> <span class="id">{{ row.game_id }}</span></td>
            <td class="num">{{ row.critic_total }}</td>
            <td class="num">{{ row.dishes_served }}</td>
            <td class="num">{{ row.redos }}</td>
            <td class="num">{{ row.games_finished }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="board.me && !meInTop" class="card mine">
        You are number {{ board.me.rank }}: {{ board.me.critic_total }} points from {{ board.me.dishes_served }}
        served {{ board.me.dishes_served === 1 ? 'dish' : 'dishes' }}.
      </p>
      <p v-else-if="!board.me" class="rule">Your first finished round puts you on the board.</p>
    </template>
  </section>
</template>

<style scoped>
.board { --ink: #2b1a1f; --cream: #fff4e0; --tomato: #e2412e; --sun: #ffc83d; --teal: #2e9188;
  max-width: 980px; margin: 0 auto; }
.head { display: flex; align-items: center; justify-content: space-between; gap: 1rem; flex-wrap: wrap; }
h1 { font-family: var(--display); font-size: 3rem; color: var(--sun); margin: 0; }
.cook { font-family: var(--display); font-size: 1.5rem; font-weight: 800; color: #fff; background: var(--tomato);
  border: 3px solid var(--ink); border-radius: 16px; padding: 0.4rem 1.2rem; box-shadow: 0 5px 0 var(--ink);
  text-decoration: none; }
.rule { color: var(--bone, #e8e2d6); margin: 0.6rem 0 1rem; }
.card { background: var(--cream); color: var(--ink); border: 3px solid var(--ink); border-radius: 20px;
  box-shadow: 0 6px 0 var(--ink); padding: 1rem 1.2rem; }
table.card { width: 100%; border-collapse: separate; border-spacing: 0; padding: 0.4rem 0.8rem; }
th { text-align: left; font-family: var(--display); font-size: 1.2rem; padding: 0.5rem; color: var(--teal); }
td { padding: 0.55rem 0.5rem; border-top: 2px solid #ecd9bf; font-size: 1.05rem; }
.num, .rank { font-variant-numeric: tabular-nums; }
.rank { font-family: var(--display); font-size: 1.4rem; font-weight: 800; color: var(--tomato); }
.id { color: #7a6468; font-size: 0.9rem; margin-left: 0.4rem; }
tr.me td { background: #fff0b8; }
.mine { margin-top: 1rem; font-weight: 700; }
.small { border: 2px solid var(--ink); border-radius: 12px; background: var(--teal); color: #fff; font-weight: 800;
  padding: 0.3rem 0.8rem; cursor: pointer; }
</style>
