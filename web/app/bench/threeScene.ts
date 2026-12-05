// Three.js objects for the benchmark scene, mounted by the TresJS component as a primitive.
import * as THREE from 'three'
import { BOOKS, CANDLES, ROOM, books, props, proceduralTexture } from './spec'

export function buildThreeScene() {
  const root = new THREE.Group()
  const texture = (kind: 'plaster' | 'planks') => {
    const t = new THREE.CanvasTexture(proceduralTexture(kind))
    t.colorSpace = THREE.SRGBColorSpace
    t.anisotropy = 4
    return t
  }
  const plaster = new THREE.MeshStandardMaterial({ map: texture('plaster'), roughness: 0.8 })
  const planks = new THREE.MeshStandardMaterial({ map: texture('planks'), roughness: 0.65 })
  const wood = new THREE.MeshStandardMaterial({ color: new THREE.Color(0.25, 0.14, 0.07), roughness: 0.6 })

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(ROOM.width, ROOM.depth), planks)
  floor.rotation.x = -Math.PI / 2
  floor.receiveShadow = true
  root.add(floor)
  const ceiling = new THREE.Mesh(new THREE.PlaneGeometry(ROOM.width, ROOM.depth), plaster)
  ceiling.rotation.x = Math.PI / 2
  ceiling.position.y = ROOM.height
  root.add(ceiling)
  const walls = [
    { w: ROOM.width, x: 0, z: -ROOM.depth / 2, ry: 0 },
    { w: ROOM.width, x: 0, z: ROOM.depth / 2, ry: Math.PI },
    { w: ROOM.depth, x: -ROOM.width / 2, z: 0, ry: Math.PI / 2 },
    { w: ROOM.depth, x: ROOM.width / 2, z: 0, ry: -Math.PI / 2 },
  ]
  for (const wall of walls) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(wall.w, ROOM.height, 0.2), plaster)
    mesh.position.set(wall.x, ROOM.height / 2, wall.z)
    mesh.rotation.y = wall.ry
    mesh.receiveShadow = true
    root.add(mesh)
  }
  for (const side of [-1, 1]) {
    const shelf = new THREE.Mesh(new THREE.BoxGeometry(8.2, 3.4, 0.35), wood)
    shelf.position.set(0, 1.7, side * (ROOM.depth / 2 - 0.3))
    shelf.receiveShadow = true
    root.add(shelf)
  }
  const desk = new THREE.Mesh(new THREE.BoxGeometry(2, 0.08, 1), wood)
  desk.position.y = 0.78
  desk.castShadow = true
  root.add(desk)

  const bookMesh = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({ roughness: 0.9 }), BOOKS)
  const matrix = new THREE.Matrix4()
  books().forEach((b, i) => {
    matrix.compose(new THREE.Vector3(b.x, b.y, b.z), new THREE.Quaternion().setFromEuler(new THREE.Euler(0, b.ry, 0)),
      new THREE.Vector3(b.w, b.h, b.d))
    bookMesh.setMatrixAt(i, matrix)
    bookMesh.setColorAt(i, new THREE.Color(...b.color))
  })
  bookMesh.castShadow = true
  root.add(bookMesh)

  const brass = new THREE.MeshStandardMaterial({ color: new THREE.Color(0.7, 0.5, 0.2), metalness: 0.9, roughness: 0.35 })
  const knotGeometry = new THREE.TorusKnotGeometry(1, 0.3, 96, 12)
  const spinning = props().map((p) => {
    const knot = new THREE.Mesh(knotGeometry, brass)
    knot.position.set(p.x, p.y, p.z)
    knot.scale.setScalar(p.scale)
    knot.castShadow = true
    root.add(knot)
    return knot
  })
  const flame = new THREE.MeshBasicMaterial({ color: new THREE.Color(1, 0.7, 0.3) })
  const candles = CANDLES.map(([x, y, z]) => {
    const candle = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 0.25), flame)
    candle.position.set(x, y, z)
    root.add(candle)
    const light = new THREE.PointLight(new THREE.Color(1, 0.62, 0.3), 3, 6, 2)
    light.position.set(x, y + 0.25, z)
    root.add(light)
    return light
  })
  root.add(new THREE.HemisphereLight(0xb0c4de, 0x202020, 0.25))
  const spot = new THREE.SpotLight(new THREE.Color(1, 0.86, 0.68), 60, 0, Math.PI / 4.4, 0.5, 2)
  spot.position.set(0, 3.9, 0)
  spot.target.position.set(0.4, 0, 0.2)
  spot.castShadow = true
  spot.shadow.mapSize.set(1024, 1024)
  root.add(spot, spot.target)

  function update(t: number) {
    candles.forEach((light, i) => { light.intensity = 3 + Math.sin(t * 9 + i * 1.7) * 0.4 })
    spinning.forEach((mesh, i) => { if (i % 10 === 0) mesh.rotation.y += 0.01 })
  }

  return { root, update, fog: new THREE.FogExp2(new THREE.Color(0.05, 0.06, 0.09), 0.035) }
}
