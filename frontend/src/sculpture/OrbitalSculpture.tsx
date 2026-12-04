import { Canvas, useFrame } from '@react-three/fiber'
import { Environment } from '@react-three/drei'
import { Suspense, useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import * as THREE from 'three'

type Mode = 'assemble' | 'idle' | 'converge'

const RINGS = [
  { rest: [1.18, 0.22, 0.08] as const, speed: [0.11, 0.055, 0.03] as const, color: '#e8e5f4', metal: 0.08 },
  { rest: [0.28, 1.22, 0.48] as const, speed: [0.045, 0.1, 0.07] as const, color: '#d9d3e7', metal: 0.1 },
  { rest: [0.72, 0.38, 1.15] as const, speed: [0.08, 0.035, 0.09] as const, color: '#c4b4ef', metal: 0.14 },
  { rest: [0.42, 0.92, 0.18] as const, speed: [0.055, 0.08, 0.04] as const, color: '#f0edf5', metal: 0.07 },
  { rest: [1.08, 0.78, 0.62] as const, speed: [0.07, 0.045, 0.11] as const, color: '#b69af7', metal: 0.16 },
  { rest: [0.18, 0.52, 1.28] as const, speed: [0.035, 0.09, 0.06] as const, color: '#d8c9ff', metal: 0.12 },
]

function Ring({
  index,
  mode,
  reduced,
}: {
  index: number
  mode: Mode
  reduced: boolean
}) {
  const ref = useRef<THREE.Mesh>(null)
  const cfg = RINGS[index]
  const startRot = useMemo(
    () => new THREE.Euler(cfg.rest[0] + 1.65, cfg.rest[1] - 1.35, cfg.rest[2] + 1.1),
    [cfg],
  )
  const rest = useMemo(() => new THREE.Euler(...cfg.rest), [cfg])
  const startPos = useMemo(
    () =>
      new THREE.Vector3(
        Math.sin(index * 1.47) * 2.35,
        Math.cos(index * 1.13) * 2.05,
        (index - 2.5) * 0.55,
      ),
    [index],
  )
  const progress = useRef(reduced ? 1 : 0)
  const spin = useRef(index * 0.7)

  useFrame((_, dt) => {
    const mesh = ref.current
    if (!mesh) return
    const assembleTarget = 1
    progress.current = THREE.MathUtils.damp(progress.current, assembleTarget, 1.85, dt)
    const assemble = progress.current
    mesh.scale.setScalar(THREE.MathUtils.lerp(0.12, 1, assemble))
    mesh.position.lerpVectors(startPos, new THREE.Vector3(0, 0, 0), assemble)

    if (mode === 'converge') {
      mesh.rotation.x = THREE.MathUtils.damp(mesh.rotation.x, Math.PI / 2 + index * 0.035, 3.4, dt)
      mesh.rotation.y = THREE.MathUtils.damp(mesh.rotation.y, 0.045 * index, 3.4, dt)
      mesh.rotation.z = THREE.MathUtils.damp(mesh.rotation.z, index * 0.52, 3.4, dt)
      return
    }

    if (!reduced) spin.current += dt
    const x = THREE.MathUtils.lerp(startRot.x, rest.x, assemble)
    const y = THREE.MathUtils.lerp(startRot.y, rest.y, assemble)
    const z = THREE.MathUtils.lerp(startRot.z, rest.z, assemble)
    mesh.rotation.x = x + (reduced ? 0 : Math.sin(spin.current * cfg.speed[0]) * 0.1)
    mesh.rotation.y = y + (reduced ? 0 : spin.current * cfg.speed[1] * 0.28)
    mesh.rotation.z = z + (reduced ? 0 : Math.cos(spin.current * cfg.speed[2]) * 0.07)
  })

  return (
    <mesh ref={ref} rotation={cfg.rest as unknown as [number, number, number]}>
      <torusGeometry args={[1.08, 0.048, 36, 192]} />
      <meshPhysicalMaterial
        color={cfg.color}
        metalness={1}
        roughness={cfg.metal}
        iridescence={0.72}
        iridescenceIOR={1.22}
        iridescenceThicknessRange={[80, 380]}
        clearcoat={1}
        clearcoatRoughness={0.12}
        envMapIntensity={1.85}
        reflectivity={1}
        specularIntensity={1}
      />
    </mesh>
  )
}

function Scene({ mode, reduced, pointer }: { mode: Mode; reduced: boolean; pointer: { x: number; y: number } }) {
  const group = useRef<THREE.Group>(null)
  useFrame((state, dt) => {
    if (!group.current) return
    const t = reduced ? 0 : state.clock.elapsedTime
    const tx = pointer.y * 0.2 + Math.sin(t * 0.22) * 0.035
    const ty = pointer.x * 0.24 + t * 0.06
    group.current.rotation.x = THREE.MathUtils.damp(group.current.rotation.x, tx, 2.6, dt)
    group.current.rotation.y = THREE.MathUtils.damp(group.current.rotation.y, ty, 2.6, dt)
  })
  return (
    <>
      <ambientLight intensity={0.28} />
      <spotLight position={[4.2, 5.2, 3.2]} intensity={32} color="#f7f4ff" angle={0.42} penumbra={0.85} />
      <spotLight position={[-4.2, -2.2, 2.8]} intensity={18} color="#8d74e8" angle={0.55} penumbra={1} />
      <pointLight position={[0, 0.2, 2.6]} intensity={7} color="#cbb6ff" />
      <Environment preset="studio" environmentIntensity={0.92} />
      <group ref={group}>
        {RINGS.map((_, i) => (
          <Ring key={i} index={i} mode={mode} reduced={reduced} />
        ))}
      </group>
    </>
  )
}

function Fallback({ compact }: { compact?: boolean }) {
  return (
    <div className={`sculpture-fallback ${compact ? 'compact' : ''}`} role="img" aria-label="Six interlocking metallic rings">
      {Array.from({ length: 6 }).map((_, i) => (
        <span key={i} className={`fallback-ring r${i + 1}`} />
      ))}
    </div>
  )
}

export function OrbitalSculpture({
  compact = false,
  converge = false,
}: {
  compact?: boolean
  converge?: boolean
}) {
  const [webgl, setWebgl] = useState(true)
  const [inView, setInView] = useState(true)
  const stageRef = useRef<HTMLDivElement>(null)
  const [mode, setMode] = useState<Mode>('assemble')
  const [pointer, setPointer] = useState({ x: 0, y: 0 })
  const reduced =
    typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

  useEffect(() => {
    try {
      const c = document.createElement('canvas')
      const gl = c.getContext('webgl2') || c.getContext('webgl')
      setWebgl(Boolean(gl))
    } catch {
      setWebgl(false)
    }
    const el = stageRef.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver(
      ([entry]) => setInView(entry.isIntersecting),
      { threshold: 0.05 },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [])

  useEffect(() => {
    if (converge) {
      setMode('converge')
      return
    }
    const t = window.setTimeout(() => setMode('idle'), reduced ? 0 : 1800)
    return () => window.clearTimeout(t)
  }, [converge, reduced])

  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    if (compact || reduced) return
    const r = e.currentTarget.getBoundingClientRect()
    setPointer({
      x: ((e.clientX - r.left) / r.width - 0.5) * 2,
      y: ((e.clientY - r.top) / r.height - 0.5) * 2,
    })
  }

  return (
    <div
      ref={stageRef}
      className={`sculpture-stage ${compact ? 'compact' : ''}`}
      onPointerMove={onMove}
      onPointerLeave={() => setPointer({ x: 0, y: 0 })}
    >
      <div className="sculpture-glow" aria-hidden="true" />
      {webgl ? (
        <Canvas
          frameloop={inView ? 'always' : 'demand'}
          dpr={[1, 1.5]}
          gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
          camera={{ position: [0, 0, compact ? 4.35 : 3.75], fov: 34 }}
          onCreated={({ gl }) => {
            gl.setClearColor(0x000000, 0)
            gl.toneMapping = THREE.ACESFilmicToneMapping
            gl.toneMappingExposure = 1.05
          }}
        >
          <Suspense fallback={null}>
            <Scene mode={converge ? 'converge' : mode} reduced={reduced} pointer={pointer} />
          </Suspense>
        </Canvas>
      ) : (
        <Fallback compact={compact} />
      )}
    </div>
  )
}
