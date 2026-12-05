<script setup lang="ts">
import type { ApiFailure } from '~/composables/useApi'

useHead({ title: 'Sign in · AI Arcade' })

type Mode = 'signin' | 'register' | 'forgot'
const mode = ref<Mode>('signin')
const busy = ref(false)
const failure = ref<ApiFailure | null>(null)
const notice = ref('')
const resetEnabled = ref(true)
const { signIn, register } = useSession()
const { call } = useApi()

const form = reactive({ email: '', username: '', password: '', password_again: '' })
const rules = computed(() => checkPassword(form.password, form.email, form.username))
const rulesMet = computed(() => rules.value.every((rule) => rule.ok))

onMounted(async () => {
  try {
    const info = await call<{ reset_enabled: boolean }>('auth/rules')
    resetEnabled.value = info.reset_enabled
  } catch {
    // The rules list is a convenience; the forms still work without it.
  }
})

function switchTo(next: Mode) {
  mode.value = next
  failure.value = null
  notice.value = ''
}

async function submit() {
  busy.value = true
  failure.value = null
  notice.value = ''
  try {
    if (mode.value === 'signin') {
      await signIn(form.email, form.password)
      await navigateTo('/')
    } else if (mode.value === 'register') {
      await register({ ...form })
      await navigateTo('/')
    } else {
      const reply = await call<{ message: string }>('auth/forgot', { method: 'POST', body: { email: form.email } })
      notice.value = reply.message
    }
  } catch (error) {
    failure.value = error as ApiFailure
  } finally {
    busy.value = false
  }
}

const heading = computed(() => ({ signin: 'Sign in', register: 'Create your account', forgot: 'Reset your password' })[mode.value])
const action = computed(() => ({ signin: 'Sign in', register: 'Create account', forgot: 'Send reset link' })[mode.value])
</script>

<template>
  <div class="door">
    <section class="panel" aria-labelledby="door-heading">
      <h1 id="door-heading">{{ heading }}</h1>
      <p v-if="mode === 'signin'" class="muted">Three games are waiting inside. Sign in to play.</p>
      <p v-else-if="mode === 'register'" class="muted">One account opens all three games.</p>
      <p v-else class="muted">Enter your email and we will send a link that works once, for 30 minutes.</p>

      <div v-if="failure && !Object.keys(failure.fields).length" class="notice bad" role="alert">{{ failure.message }}</div>
      <div v-if="notice" class="notice good" role="status">{{ notice }}</div>

      <form v-if="!(mode === 'forgot' && !resetEnabled)" novalidate @submit.prevent="submit">
        <div class="field">
          <label for="email">Email</label>
          <input id="email" v-model="form.email" type="email" autocomplete="email" required />
          <span v-if="failure?.fields.email" class="error">{{ failure.fields.email }}</span>
        </div>
        <div v-if="mode === 'register'" class="field">
          <label for="username">Username</label>
          <input id="username" v-model="form.username" autocomplete="username" maxlength="20" required />
          <span class="muted hint">3 to 20 characters: letters, numbers and underscore. Shown on leaderboards.</span>
          <span v-if="failure?.fields.username" class="error">{{ failure.fields.username }}</span>
        </div>
        <div v-if="mode !== 'forgot'" class="field">
          <label for="password">Password</label>
          <input id="password" v-model="form.password" type="password"
                 :autocomplete="mode === 'register' ? 'new-password' : 'current-password'" required />
          <span v-if="failure?.fields.password" class="error">{{ failure.fields.password }}</span>
        </div>
        <ul v-if="mode === 'register'" class="rules" aria-label="Password rules">
          <li v-for="rule in rules" :key="rule.id" :class="{ ok: rule.ok }">
            <span aria-hidden="true">{{ rule.ok ? '✓' : '·' }}</span> {{ rule.text }}
            <span class="visually-hidden">{{ rule.ok ? '(met)' : '(not met yet)' }}</span>
          </li>
        </ul>
        <div v-if="mode === 'register'" class="field">
          <label for="password_again">Type the password again</label>
          <input id="password_again" v-model="form.password_again" type="password" autocomplete="new-password" required />
          <span v-if="failure?.fields.password_again" class="error">{{ failure.fields.password_again }}</span>
        </div>
        <button class="button" type="submit" :disabled="busy || (mode === 'register' && !rulesMet)">
          {{ busy ? 'Please wait…' : action }}
        </button>
      </form>
      <p v-else class="notice" role="status">Password reset is off on this arcade.</p>

      <nav class="switches" aria-label="Other options">
        <button v-if="mode !== 'signin'" type="button" class="link" @click="switchTo('signin')">I have an account</button>
        <button v-if="mode !== 'register'" type="button" class="link" @click="switchTo('register')">Create an account</button>
        <button v-if="mode !== 'forgot'" type="button" class="link" @click="switchTo('forgot')">Forgot your password?</button>
      </nav>
    </section>
    <ArcadeFacade class="facade" :lit="false" decorative />
  </div>
</template>

<style scoped>
.door {
  display: grid;
  grid-template-columns: minmax(18rem, 26rem) 1fr;
  gap: clamp(2rem, 6vw, 6rem);
  align-items: center;
  max-width: 76rem;
  margin: 0 auto;
}

h1 {
  font-size: var(--step-3);
}

.panel form {
  margin-top: 1.5rem;
}

.hint {
  font-size: var(--step--1);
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

.switches {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  margin-top: 1.5rem;
}

.link {
  background: none;
  border: none;
  padding: 0;
  color: var(--bone);
  font: inherit;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
}

@media (max-width: 860px) {
  .door {
    grid-template-columns: 1fr;
  }

  .facade {
    display: none;
  }
}
</style>
