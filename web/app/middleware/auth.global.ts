// Sends signed-out visitors to /login. This is only for the player's comfort: the gateway refuses every game
// call without a valid session whatever the page does.
//
// The decision is made in the browser. Nuxt runs this middleware on the server and then again in the browser for
// the first page; only the browser can renew an expired 15-minute session (the refresh cookie is sent to
// /api/auth only), so the server never redirects on its own.
const PUBLIC = new Set(['/login', '/reset-password'])

export default defineNuxtRouteMiddleware(async (to) => {
  const { player, checked, load } = useSession()
  if (import.meta.server) {
    await load()
    if (player.value && to.path === '/login') return navigateTo('/')
    return
  }
  if (!player.value || !checked.value) await load()
  if (PUBLIC.has(to.path)) {
    if (player.value && to.path === '/login') return navigateTo('/')
    return
  }
  if (!player.value) return navigateTo('/login')
})
