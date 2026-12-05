<script setup lang="ts">
import type { ApiFailure } from '~/composables/useApi'

useHead({ title: 'Choose a new password · AI Arcade' })

// The link carries its token after '#', which browsers never send to a server. It is read once, then removed
// from the address bar and history.
const token = ref('')
const form = reactive({ password: '', password_again: '' })
const busy = ref(false)
const done = ref('')
const failure = ref<ApiFailure | null>(null)
const { call } = useApi()
const rules = computed(() => checkPassword(form.password, '', ''))

onMounted(() => {
  const match = window.location.hash.match(/token=([A-Za-z0-9_-]+)/)
  token.value = match?.[1] ?? ''
  history.replaceState(null, '', window.location.pathname)
})

async function submit() {
  busy.value = true
  failure.value = null
  try {
    const reply = await call<{ message: string }>('auth/reset', { method: 'POST', body: { token: token.value, ...form } })
    done.value = reply.message
  } catch (error) {
    failure.value = error as ApiFailure
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="reset">
    <h1>Choose a new password</h1>
    <div v-if="done" class="notice good" role="status">
      {{ done }} <NuxtLink to="/login">Sign in</NuxtLink>
    </div>
    <template v-else>
      <p v-if="!token" class="notice bad">This page needs the link from your email. Ask for a new link from the sign-in page.</p>
      <div v-if="failure" class="notice bad" role="alert">
        {{ Object.values(failure.fields)[0] ?? failure.message }}
      </div>
      <form novalidate @submit.prevent="submit">
        <div class="field">
          <label for="password">New password</label>
          <input id="password" v-model="form.password" type="password" autocomplete="new-password" required />
        </div>
        <ul class="rules" aria-label="Password rules">
          <li v-for="rule in rules" :key="rule.id" :class="{ ok: rule.ok }">{{ rule.ok ? '✓' : '·' }} {{ rule.text }}</li>
        </ul>
        <div class="field">
          <label for="password_again">Type it again</label>
          <input id="password_again" v-model="form.password_again" type="password" autocomplete="new-password" required />
        </div>
        <button class="button" type="submit" :disabled="busy || !token">{{ busy ? 'Please wait…' : 'Save new password' }}</button>
      </form>
    </template>
  </section>
</template>

<style scoped>
.reset {
  max-width: 26rem;
}

.rules {
  list-style: none;
  padding: 0;
  margin: -0.25rem 0 1rem;
  font-size: var(--step--1);
  color: var(--bone-dim);
}

.rules li.ok {
  color: var(--ok);
}
</style>
