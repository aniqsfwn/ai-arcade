<script setup lang="ts">
// Fridge Wars phase 2 prototype (development only): one station, the hero ingredient, the fridge close-up, one camera
// rig and one lighting setup. Hidden unless the server runs with NUXT_PUBLIC_DEV_TOOLS=true.
definePageMeta({ layout: false })
const config = useRuntimeConfig()
if (!config.public.devTools) throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })
useHead({ title: 'Fridge Wars prototype' })
</script>

<template>
  <KitchenPrototype />
</template>
