<script setup lang="ts">
// TresJS version of the benchmark scene: TresCanvas owns the renderer and loop; the scene content comes from
// buildThreeScene() so both engines draw the same objects.
import { TresCanvas } from '@tresjs/core'
import * as THREE from 'three'
import { buildThreeScene } from '~/bench/threeScene'
import { FrameRecorder, gpuName, heapMB, walk, type BenchResult } from '~/bench/spec'

const props = defineProps<{ startedAt: number }>()
const emit = defineEmits<{ done: [result: BenchResult] }>()

const built = buildThreeScene()
const camera = new THREE.PerspectiveCamera(70, 16 / 9, 0.05, 100)
const recorder = new FrameRecorder()
let renderer: THREE.WebGLRenderer | null = null
let startupMs = 0
let t = 0
let last = 0
let finished = false
let cpuStart = 0

function onReady(context: any) {
  const scene: THREE.Scene = context.scene.value ?? context.scene
  scene.fog = built.fog
  scene.background = new THREE.Color(0.03, 0.04, 0.07)
  renderer = (context.renderer?.instance ?? context.renderer?.value ?? context.renderer) as THREE.WebGLRenderer
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFShadowMap
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.setPixelRatio(1)
  recorder.done.then(() => {
    finished = true
    const info = renderer!.info.render
    emit('done', {
      engine: 'TresJS 5.12.0 (Three.js 0.187.0)',
      startupMs: Math.round(startupMs),
      ...recorder.summary(),
      drawCalls: info.calls,
      triangles: info.triangles,
      heapMB: heapMB(),
      gpu: gpuName(renderer!.getContext()),
      resolution: `${renderer!.domElement.width}x${renderer!.domElement.height}`,
    })
  })
}

function onBeforeLoop() {
  cpuStart = performance.now()
  const now = performance.now() / 1000
  t += last ? now - last : 0
  last = now
  const pose = walk(t)
  camera.position.set(...pose.position)
  camera.lookAt(...pose.target)
  built.update(t)
}

function onLoop() {
  if (!startupMs) startupMs = performance.now() - props.startedAt
  if (!finished) recorder.frame(performance.now() - cpuStart)
}
</script>

<template>
  <TresCanvas :antialias="true" render-mode="always" @ready="onReady" @before-loop="onBeforeLoop" @loop="onLoop">
    <primitive :object="camera" />
    <primitive :object="built.root" />
  </TresCanvas>
</template>
