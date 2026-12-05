// Fridge Wars' own development server: the same app, built into its own folders so it never touches the Midnight
// Mansion server's build (.nuxt, .output) or Vite cache, nor the Quiz Showdown server's. The root nuxt.config.ts does
// not set these options, so this layer's values apply. Start it with:
//   NUXT_PUBLIC_DEV_TOOLS=true nuxt dev --extends ./kitchen-devserver --port 3101 --strictPort --no-takeover --no-tui
export default defineNuxtConfig({
  buildDir: '.nuxt-kitchen',
  vite: { cacheDir: 'node_modules/.cache/vite-kitchen' },
  nitro: { output: { dir: '.output-kitchen' } },
})
