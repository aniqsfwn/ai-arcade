<script setup lang="ts">
// Fridge Wars cast bench in the engine (development only): draw calls and frame time of the four characters, as built
// or merged at export. Hidden unless the server runs with NUXT_PUBLIC_DEV_TOOLS=true.
definePageMeta({ layout: false })
const config = useRuntimeConfig()
if (!config.public.devTools) throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })
useHead({ title: 'Fridge Wars cast bench' })
</script>

<template>
  <KitchenCastBench />
</template>
