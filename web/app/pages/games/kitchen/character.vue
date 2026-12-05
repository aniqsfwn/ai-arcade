<script setup lang="ts">
// Fridge Wars prototype character in the engine (development only). Hidden unless the server runs with
// NUXT_PUBLIC_DEV_TOOLS=true.
definePageMeta({ layout: false })
const config = useRuntimeConfig()
if (!config.public.devTools) throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })
useHead({ title: 'Fridge Wars prototype chef' })
</script>

<template>
  <KitchenCharacterTest />
</template>
