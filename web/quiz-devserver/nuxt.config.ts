// Quiz Showdown's own development server: the same app, built into its own folders so it never touches the
// Midnight Mansion server's build (.nuxt, .output) or Vite cache. The root nuxt.config.ts does not set these
// options, so this layer's values apply. Start it with:
//   nuxt dev --extends ./quiz-devserver --port 3102 --no-takeover
export default defineNuxtConfig({
  buildDir: '.nuxt-quiz',
  vite: { cacheDir: 'node_modules/.cache/vite-quiz' },
  nitro: { output: { dir: '.output-quiz' } },
})
