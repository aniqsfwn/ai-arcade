// AI Arcade web app: one Nuxt 4 app for sign-in, the game picker and all three game screens.
// The browser talks only to this app; server/api/[...path].ts forwards allowed paths to the gateway.
import { fileURLToPath } from 'node:url'

const repoRoot = fileURLToPath(new URL('..', import.meta.url))

export default defineNuxtConfig({
  compatibilityDate: '2026-11-01',
  devtools: { enabled: false },
  css: [
    '@fontsource-variable/big-shoulders-display',
    '@fontsource-variable/atkinson-hyperlegible-next',
    '~/assets/css/main.css',
  ],
  devServer: { port: 3100, host: 'localhost' },
  runtimeConfig: {
    // NUXT_GATEWAY_URL and NUXT_TRUST_PROXY override these at run time.
    gatewayUrl: 'http://127.0.0.1:8300',
    trustProxy: false,
    public: {
      // NUXT_PUBLIC_DEV_TOOLS=true shows the development pages (the character lab); never set in a player build.
      devTools: false,
    },
  },
  app: {
    head: {
      htmlAttrs: { lang: 'en' },
      title: 'AI Arcade',
      meta: [
        { name: 'viewport', content: 'width=device-width, initial-scale=1' },
        { name: 'color-scheme', content: 'dark' },
        { name: 'theme-color', content: '#0f1526' },
        { name: 'referrer', content: 'no-referrer' },
      ],
    },
  },
  routeRules: {
    '/**': {
      headers: {
        'X-Content-Type-Options': 'nosniff',
        'X-Frame-Options': 'DENY',
        'Referrer-Policy': 'no-referrer',
        'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
      },
    },
  },
  vite: {
    // The password-rule list is shared with the gateway, so the live tick and the server agree.
    server: { fs: { allow: [repoRoot] } },
    optimizeDeps: { include: ['@babylonjs/core', 'three'] },
  },
  vue: {
    // TresJS renders <Tres*> tags and <primitive> with its own renderer, not as Vue components.
    compilerOptions: {
      isCustomElement: (tag: string) => (tag.startsWith('Tres') && tag !== 'TresCanvas') || tag === 'primitive',
    },
  },
  typescript: { strict: true },
})
