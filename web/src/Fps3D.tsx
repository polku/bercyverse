import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { PointerLockControls } from 'three/addons/controls/PointerLockControls.js'
import type Graph from 'graphology'
import type { Dataset, Kind } from './dataset'
import { pos3d } from './graph'

interface Props {
  ds: Dataset
  graph: Graph
  revealed: Set<string>
  frontier: Set<string>
  selected: string | null
  onSelect: (id: string | null) => void
  masques: Set<Kind>
}

const BG = 0x0b0e16
const FOG_COLOR = 0x6b7a9c
const SPEED = 140
const SPRINT = 480

function makeLabel(text: string, color: string, height: number): THREE.Sprite {
  const c = document.createElement('canvas')
  c.width = 512
  c.height = 96
  const ctx = c.getContext('2d')!
  ctx.font = '600 40px system-ui, sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillStyle = color
  ctx.shadowColor = '#000'
  ctx.shadowBlur = 8
  ctx.fillText(text, 256, 48, 496)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false, fog: false })
  const s = new THREE.Sprite(mat)
  s.scale.set(height * (512 / 96), height, 1)
  s.userData.h = height // hauteur de référence, pour plafonner la taille à l'écran
  return s
}

export default function Fps3D({ ds, graph, revealed, frontier, selected, onSelect, masques }: Props) {
  const mountRef = useRef<HTMLDivElement>(null)
  const aimRef = useRef<HTMLDivElement>(null)
  const hintRef = useRef<HTMLDivElement>(null)
  const joyRef = useRef({ x: 0, y: 0 })
  const vertRef = useRef(0)
  const knobRef = useRef<HTMLDivElement>(null)
  const tactile = useRef(typeof matchMedia === 'function' && matchMedia('(pointer: coarse)').matches).current

  const propsRef = useRef({ revealed, frontier, selected, onSelect, masques })
  propsRef.current = { revealed, frontier, selected, onSelect, masques }
  const applyRef = useRef<() => void>(() => {})
  const flyToRef = useRef<(id: string) => void>(() => {})
  const clickedRef = useRef<string | null>(null)

  useEffect(() => {
    const mount = mountRef.current!
    const scene = new THREE.Scene()
    scene.background = new THREE.Color(BG)
    scene.fog = new THREE.FogExp2(BG, 0.00055)

    const camera = new THREE.PerspectiveCamera(70, mount.clientWidth / mount.clientHeight, 0.5, 8000)
    const renderer = new THREE.WebGLRenderer({ antialias: true })
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
    renderer.setSize(mount.clientWidth, mount.clientHeight)
    mount.appendChild(renderer.domElement)

    scene.add(new THREE.HemisphereLight(0xbfd4ff, 0x1a1f33, 1.4))
    const floor = new THREE.GridHelper(4000, 80, 0x2a3350, 0x1c2238)
    floor.position.y = -150
    scene.add(floor)

    const byId = new Map(ds.nodes.map((n) => [n.id, n]))

    // --- Nœuds (une sphère par nœud ; les étiquettes sont créées à la découverte)
    const nodeMeshes = new Map<string, THREE.Mesh>()
    const nodeLabels = new Map<string, THREE.Sprite>()
    const baseColor = new Map<string, THREE.Color>()
    graph.forEachNode((id, a) => {
      const n = byId.get(id)!
      const col = new THREE.Color(a.color as string)
      baseColor.set(id, col)
      const r = (a.size as number) * 0.45
      const mesh = new THREE.Mesh(
        // mêmes formes que la carte 2D : losange (octaèdre) = programme, carré (cube) = opérateur et catégorie, disque (sphère) = le reste
        a.shape === 'diamond' ? new THREE.OctahedronGeometry(r * 1.25) : a.shape === 'square' ? new THREE.BoxGeometry(r * 1.5, r * 1.5, r * 1.5) : new THREE.SphereGeometry(r, 16, 12),
        new THREE.MeshStandardMaterial({ color: col, emissive: col, emissiveIntensity: 0.5, roughness: 0.5 }),
      )
      const p = pos3d(n)
      mesh.position.set(p.x, p.y, p.z)
      mesh.userData = { id, r }
      scene.add(mesh)
      nodeMeshes.set(id, mesh)
    })
    const ensureLabel = (id: string) => {
      if (nodeLabels.has(id)) return nodeLabels.get(id)!
      const mesh = nodeMeshes.get(id)!
      const label = makeLabel(byId.get(id)!.name, '#e8ecf4', Math.max(5, mesh.userData.r * 0.6 + 3))
      label.position.set(mesh.position.x, mesh.position.y + mesh.userData.r + 5, mesh.position.z)
      scene.add(label)
      nodeLabels.set(id, label)
      return label
    }

    // --- Missions : repères d'orientation toujours visibles
    const missionLabels: THREE.Sprite[] = []
    for (const t of ds.territories) {
      const m = nodeMeshes.get(t.id)
      if (!m) continue
      const s = makeLabel(t.name.toUpperCase(), t.color, 16)
      s.position.set(m.position.x, m.position.y + 40, m.position.z)
      scene.add(s)
      missionLabels.push(s)
      s.userData.nodeId = t.id
    }

    // --- Arêtes (cylindres : l'épaisseur traduit le montant des flux)
    const edgeMeshes = new Map<string, THREE.Mesh>()
    const Y = new THREE.Vector3(0, 1, 0)
    graph.forEachEdge((e, a, from, to) => {
      const pa = nodeMeshes.get(from)!.position
      const pb = nodeMeshes.get(to)!.position
      const dir = new THREE.Vector3().subVectors(pb, pa)
      const len = dir.length()
      const m = new THREE.Mesh(
        new THREE.CylinderGeometry(1, 1, 1, 5),
        new THREE.MeshBasicMaterial({ color: a.kind === 'flux' ? 0xc9a24b : 0x7a8aa8, transparent: true, opacity: 0.5 }),
      )
      const r = Math.min(0.7, Math.max(0.2, (a.size as number) * 0.1))
      m.scale.set(r, len, r)
      m.position.copy(pa).addScaledVector(dir, 0.5)
      m.quaternion.setFromUnitVectors(Y, dir.normalize())
      scene.add(m)
      edgeMeshes.set(e, m)
    })

    // --- Brouillard de guerre : mise à jour selon l'état React
    const apply = () => {
      const { revealed: rev, frontier: fr, selected: sel, masques: mq } = propsRef.current
      const cache = (id: string) => mq.has(byId.get(id)!.kind)
      for (const [id, mesh] of nodeMeshes) {
        const isRev = rev.has(id)
        const isFr = fr.has(id)
        const cache_ = cache(id)
        mesh.visible = (isRev || isFr) && !cache_
        const mat = mesh.material as THREE.MeshStandardMaterial
        const col = isRev ? baseColor.get(id)! : new THREE.Color(FOG_COLOR)
        mat.color.copy(col)
        mat.emissive.copy(col)
        mat.emissiveIntensity = id === sel ? 1.2 : isRev ? 0.85 : 0.5
        mesh.scale.setScalar(id === sel ? 1.3 : isFr && !isRev ? 0.75 : 1)
        if (isRev && !cache_) ensureLabel(id).visible = true
        else {
          const l = nodeLabels.get(id)
          if (l) l.visible = false
        }
      }
      missionLabels.forEach((sp) => {
        const nid = sp.userData.nodeId as string
        sp.visible = !byId.has(nid) || !cache(nid)
      })
      graph.forEachEdge((e, _a, from, to) => {
        const m = edgeMeshes.get(e)!
        const ra = rev.has(from)
        const rb = rev.has(to)
        m.visible = (ra || rb) && !cache(from) && !cache(to)
        ;(m.material as THREE.MeshBasicMaterial).opacity = ra && rb ? 0.5 : 0.2
      })
    }
    applyRef.current = apply
    apply()

    // --- Caméra : départ face à la racine
    const root = nodeMeshes.get(ds.root)!.position
    camera.position.set(root.x, root.y + 60, root.z + 420)
    camera.lookAt(root)
    const controls = new PointerLockControls(camera, renderer.domElement)

    const flyTarget = { pos: null as THREE.Vector3 | null, quat: null as THREE.Quaternion | null }
    flyToRef.current = (id) => {
      const mesh = nodeMeshes.get(id)
      if (!mesh) return
      const r = mesh.userData.r as number
      const away = new THREE.Vector3().subVectors(camera.position, mesh.position)
      if (away.lengthSq() < 1) away.set(0, 0.2, 1)
      away.normalize()
      flyTarget.pos = mesh.position.clone().addScaledVector(away, r * 3 + 45)
      const look = new THREE.Object3D()
      look.position.copy(flyTarget.pos)
      look.lookAt(mesh.position)
      flyTarget.quat = look.quaternion.clone()
    }

    // --- Entrées
    const keys = new Set<string>()
    const down = (e: KeyboardEvent) => {
      if (controls.isLocked) {
        keys.add(e.code)
        flyTarget.pos = null
      }
    }
    const up = (e: KeyboardEvent) => keys.delete(e.code)
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)

    const onLock = () => {
      if (hintRef.current) hintRef.current.style.display = 'none'
    }
    const onUnlock = () => {
      keys.clear()
      if (hintRef.current) hintRef.current.style.display = 'flex'
    }
    controls.addEventListener('lock', onLock)
    controls.addEventListener('unlock', onUnlock)

    let aimed: string | null = null
    const choisir = (id: string | null) => {
      clickedRef.current = id
      propsRef.current.onSelect(id)
    }
    // --- Tactile : un doigt qui glisse regarde autour, un appui bref sélectionne
    const cv = renderer.domElement
    const eul = new THREE.Euler(0, 0, 0, 'YXZ')
    let doigt: { id: number; x: number; y: number; x0: number; y0: number; t0: number } | null = null
    const tDown = (e: PointerEvent) => {
      if (e.pointerType === 'mouse' || doigt) return
      doigt = { id: e.pointerId, x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, t0: performance.now() }
      cv.setPointerCapture(e.pointerId)
      if (hintRef.current) hintRef.current.style.display = 'none'
    }
    const tMove = (e: PointerEvent) => {
      if (!doigt || e.pointerId !== doigt.id) return
      eul.setFromQuaternion(camera.quaternion, 'YXZ')
      eul.y -= (e.clientX - doigt.x) * 0.005
      eul.x = Math.max(-1.5, Math.min(1.5, eul.x - (e.clientY - doigt.y) * 0.005))
      camera.quaternion.setFromEuler(eul)
      flyTarget.pos = null
      doigt.x = e.clientX
      doigt.y = e.clientY
    }
    const tUp = (e: PointerEvent) => {
      if (!doigt || e.pointerId !== doigt.id) return
      const bref = Math.hypot(e.clientX - doigt.x0, e.clientY - doigt.y0) < 10 && performance.now() - doigt.t0 < 350
      doigt = null
      if (!bref) return
      const r = cv.getBoundingClientRect()
      const rc = new THREE.Raycaster()
      rc.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera)
      const cibles: THREE.Object3D[] = []
      for (const m of nodeMeshes.values()) if (m.visible) cibles.push(m)
      const h = rc.intersectObjects(cibles, false)[0]
      choisir(h ? (h.object.userData.id as string) : null)
    }
    if (tactile) {
      cv.addEventListener('pointerdown', tDown)
      cv.addEventListener('pointermove', tMove)
      cv.addEventListener('pointerup', tUp)
      cv.addEventListener('pointercancel', tUp)
    }
    renderer.domElement.addEventListener('click', () => {
      if (tactile) return
      if (!controls.isLocked) {
        controls.lock()
      } else choisir(aimed)
    })

    const onResize = () => {
      camera.aspect = mount.clientWidth / mount.clientHeight
      camera.updateProjectionMatrix()
      renderer.setSize(mount.clientWidth, mount.clientHeight)
    }
    window.addEventListener('resize', onResize)

    // --- Boucle
    const raycaster = new THREE.Raycaster()
    const center = new THREE.Vector2(0, 0)
    const vel = new THREE.Vector3()
    const fwd = new THREE.Vector3()
    const right = new THREE.Vector3()
    const want = new THREE.Vector3()
    let last = performance.now()
    let raf = 0

    const loop = () => {
      raf = requestAnimationFrame(loop)
      const now = performance.now()
      const dt = Math.min((now - last) / 1000, 0.1)
      last = now

      camera.getWorldDirection(fwd)
      right.crossVectors(fwd, camera.up).normalize()
      want.set(0, 0, 0)
      if (keys.has('KeyW') || keys.has('ArrowUp')) want.add(fwd)
      if (keys.has('KeyS') || keys.has('ArrowDown')) want.sub(fwd)
      if (keys.has('KeyD') || keys.has('ArrowRight')) want.add(right)
      if (keys.has('KeyA') || keys.has('ArrowLeft')) want.sub(right)
      if (keys.has('Space')) want.y += 1
      if (keys.has('KeyC')) want.y -= 1
      if (tactile) {
        const j = joyRef.current
        want.addScaledVector(fwd, -j.y).addScaledVector(right, j.x)
        want.y += vertRef.current
        if (want.lengthSq() > 0) flyTarget.pos = null
      }
      const mag = Math.min(1, want.length())
      if (mag > 0) want.normalize().multiplyScalar(mag * (keys.has('ShiftLeft') ? SPRINT : SPEED))
      vel.lerp(want, 1 - Math.exp(-dt * 8))
      camera.position.addScaledVector(vel, dt)

      if (flyTarget.pos && flyTarget.quat) {
        const k = 1 - Math.exp(-dt * 3.5)
        camera.position.lerp(flyTarget.pos, k)
        camera.quaternion.slerp(flyTarget.quat, k)
        if (camera.position.distanceTo(flyTarget.pos) < 0.5) flyTarget.pos = null
      }

      if (!tactile) raycaster.setFromCamera(center, camera)
      const targets: THREE.Object3D[] = []
      for (const m of nodeMeshes.values()) if (m.visible) targets.push(m)
      const hit = tactile ? undefined : raycaster.intersectObjects(targets, false)[0]
      aimed = hit ? (hit.object.userData.id as string) : null
      if (aimRef.current) {
        if (aimed) {
          const rev = propsRef.current.revealed.has(aimed)
          aimRef.current.textContent = rev ? byId.get(aimed)!.name : '??? — cliquez pour révéler'
          aimRef.current.style.opacity = '1'
        } else aimRef.current.style.opacity = '0'
      }

      // taille apparente plafonnée : une étiquette proche de la caméra ne grossit plus au-delà de 7 % de la hauteur de vue
      const plafonner = (sp: THREE.Sprite) => {
        const h = sp.userData.h as number
        const k = Math.min(1, (0.07 * sp.position.distanceTo(camera.position)) / h)
        sp.scale.set(h * k * (512 / 96), h * k, 1)
      }
      nodeLabels.forEach(plafonner)
      missionLabels.forEach(plafonner)
      renderer.render(scene, camera)
    }
    loop()

    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
      window.removeEventListener('resize', onResize)
      cv.removeEventListener('pointerdown', tDown)
      cv.removeEventListener('pointermove', tMove)
      cv.removeEventListener('pointerup', tUp)
      cv.removeEventListener('pointercancel', tUp)
      controls.removeEventListener('lock', onLock)
      controls.removeEventListener('unlock', onUnlock)
      if (controls.isLocked) controls.unlock()
      controls.dispose()
      scene.traverse((o) => {
        const m = o as THREE.Mesh
        m.geometry?.dispose()
        const mat = m.material as THREE.Material | THREE.Material[] | undefined
        if (Array.isArray(mat)) mat.forEach((x) => x.dispose())
        else mat?.dispose()
      })
      renderer.dispose()
      renderer.domElement.remove()
    }
  }, [ds, graph])

  useEffect(() => {
    applyRef.current()
  }, [revealed, frontier, selected, masques])

  // Sélection venue d'ailleurs (lien de la fiche, URL partagée) : on s'y rend en volant.
  useEffect(() => {
    if (selected && selected !== clickedRef.current) flyToRef.current(selected)
    clickedRef.current = null
  }, [selected])

  const joyBouger = (e: React.PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    const R = r.width / 2
    let dx = (e.clientX - (r.left + R)) / R
    let dy = (e.clientY - (r.top + R)) / R
    const m = Math.hypot(dx, dy)
    if (m > 1) { dx /= m; dy /= m }
    joyRef.current = { x: dx, y: dy }
    if (knobRef.current) knobRef.current.style.transform = `translate(${dx * R * 0.6}px, ${dy * R * 0.6}px)`
  }
  const joyRelacher = () => {
    joyRef.current = { x: 0, y: 0 }
    if (knobRef.current) knobRef.current.style.transform = 'translate(0, 0)'
  }

  return (
    <div className="fps">
      <div ref={mountRef} className="fps-canvas" />
      {!tactile && <div className="crosshair" />}
      <div ref={aimRef} className="aim" />
      {tactile && (
        <>
          <div
            className="joy"
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId)
              joyBouger(e)
            }}
            onPointerMove={(e) => e.buttons || e.pointerType === 'touch' ? joyBouger(e) : undefined}
            onPointerUp={joyRelacher}
            onPointerCancel={joyRelacher}
          >
            <div ref={knobRef} className="joy-knob" />
          </div>
          <div className="vert">
            {([['▲', 1], ['▼', -1]] as const).map(([t, v]) => (
              <button
                key={t}
                aria-label={v > 0 ? 'Monter' : 'Descendre'}
                onPointerDown={(e) => {
                  e.currentTarget.setPointerCapture(e.pointerId)
                  vertRef.current = v
                }}
                onPointerUp={() => (vertRef.current = 0)}
                onPointerCancel={() => (vertRef.current = 0)}
              >
                {t}
              </button>
            ))}
          </div>
        </>
      )}
      {tactile && (
        <div ref={hintRef} className="fps-hint">
          <b>Mode exploration FPS</b>
          <span>Joystick à gauche : se déplacer · glisser le doigt : regarder autour</span>
          <span>▲ ▼ : monter / descendre · toucher une sphère : révéler et ouvrir la fiche</span>
          <span>Touchez l’écran pour commencer</span>
        </div>
      )}
      {!tactile && <div ref={hintRef} className="fps-hint">
        <b>Mode exploration FPS</b>
        <span>Cliquez pour prendre le contrôle · souris : regarder</span>
        <span>Z Q S D : avancer · Espace / C : monter / descendre · Maj : courir</span>
        <span>Clic sur une sphère : révéler et ouvrir la fiche · Échap : libérer la souris</span>
      </div>}
    </div>
  )
}
