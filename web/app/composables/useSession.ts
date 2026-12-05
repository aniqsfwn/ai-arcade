// The signed-in player, shared by every page. The session itself lives in an HttpOnly cookie that scripts
// on this page cannot read; this state only mirrors what /api/me returns.

export interface Player {
  id: string
  username: string
  email: string
  role: string
  created_at: string
}

export function useSession() {
  const player = useState<Player | null>('player', () => null)
  const checked = useState<boolean>('player-checked', () => false)
  const { call } = useApi()

  async function load(): Promise<Player | null> {
    try {
      const reply = await call<{ player: Player }>('me')
      player.value = reply.player
    } catch {
      player.value = null
    }
    checked.value = true
    return player.value
  }

  async function signIn(email: string, password: string) {
    const reply = await call<{ player: Player }>('auth/login', { method: 'POST', body: { email, password } })
    player.value = reply.player
  }

  async function register(form: { email: string; username: string; password: string; password_again: string }) {
    const reply = await call<{ player: Player }>('auth/register', { method: 'POST', body: form })
    player.value = reply.player
  }

  async function signOut(everywhere = false) {
    try {
      await call(everywhere ? 'auth/logout-all' : 'auth/logout', { method: 'POST' })
    } finally {
      player.value = null
      await navigateTo('/login')
    }
  }

  return { player, checked, load, signIn, register, signOut }
}
