import { Canvas, useFrame, useThree } from '@react-three/fiber';
import {
  Suspense,
  useEffect,
  useMemo,
  useRef,
  useState,
  type MutableRefObject,
  type PointerEvent,
} from 'react';
import * as THREE from 'three';

type Mode = 'assemble' | 'idle' | 'converge';

const ORIGIN = new THREE.Vector3(0, 0, 0);

const RINGS = [
  { rest: [1.18, 0.22, 0.08] as const, speed: [0.11, 0.055, 0.03] as const, color: '#e8e5f4', metal: 0.08 },
  { rest: [0.28, 1.22, 0.48] as const, speed: [0.045, 0.1, 0.07] as const, color: '#d9d3e7', metal: 0.1 },
  { rest: [0.72, 0.38, 1.15] as const, speed: [0.08, 0.035, 0.09] as const, color: '#c4b4ef', metal: 0.14 },
  { rest: [0.42, 0.92, 0.18] as const, speed: [0.055, 0.08, 0.04] as const, color: '#f0edf5', metal: 0.07 },
  { rest: [1.08, 0.78, 0.62] as const, speed: [0.07, 0.045, 0.11] as const, color: '#b69af7', metal: 0.16 },
  { rest: [0.18, 0.52, 1.28] as const, speed: [0.035, 0.09, 0.06] as const, color: '#d8c9ff', metal: 0.12 },
];

/**
 * Pure Three.js studio environment cubemap built via PMREMGenerator.
 * Eliminates external HDR downloads and @react-three/drei bundle weight while
 * preserving high-contrast chrome reflections for Obsidian Iris Chrome rings.
 */
function StudioEnvironment() {
  const { gl, scene } = useThree();

  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    pmrem.compileEquirectangularShader();

    const envScene = new THREE.Scene();
    envScene.background = new THREE.Color('#09070f');

    const panelGeo = new THREE.PlaneGeometry(1, 1);

    const panels: {
      pos: [number, number, number];
      rot: [number, number, number];
      scale: [number, number, number];
      color: string;
    }[] = [
      // Bright cool overhead studio softbox
      { pos: [0, 6.2, 1.5], rot: [Math.PI / 2, 0, 0], scale: [10, 6, 1], color: '#ffffff' },
      // Primary crisp silver key card
      { pos: [5.5, 3.2, 3.6], rot: [0, -Math.PI / 3, 0], scale: [6.5, 7, 1], color: '#f4f0ff' },
      // Iris violet fill panel
      { pos: [-5.8, -0.8, 3.2], rot: [0, Math.PI / 2.6, 0], scale: [7, 5.5, 1], color: '#9c7ef5' },
      // Soft platinum rear rim strip
      { pos: [0, 2.5, -6.2], rot: [0.25, 0, 0], scale: [11, 3.4, 1], color: '#dcd4f2' },
      // Deep aubergine bounce floor
      { pos: [0, -5.8, 0.8], rot: [-Math.PI / 2, 0, 0], scale: [10, 8, 1], color: '#3b2b63' },
    ];

    const materials: THREE.MeshBasicMaterial[] = [];
    for (const p of panels) {
      const mat = new THREE.MeshBasicMaterial({ color: p.color, side: THREE.DoubleSide });
      materials.push(mat);
      const mesh = new THREE.Mesh(panelGeo, mat);
      mesh.position.set(...p.pos);
      mesh.rotation.set(...p.rot);
      mesh.scale.set(...p.scale);
      envScene.add(mesh);
    }

    const renderTarget = pmrem.fromScene(envScene, 0.04);
    const prevEnv = scene.environment;
    scene.environment = renderTarget.texture;
    scene.environmentIntensity = 0.96;

    return () => {
      scene.environment = prevEnv;
      renderTarget.dispose();
      panelGeo.dispose();
      materials.forEach((m) => m.dispose());
      pmrem.dispose();
    };
  }, [gl, scene]);

  return null;
}

function Ring({
  index,
  mode,
  reduced,
  geometry,
}: {
  index: number;
  mode: Mode;
  reduced: boolean;
  geometry: THREE.TorusGeometry;
}) {
  const ref = useRef<THREE.Mesh>(null);
  const cfg = RINGS[index];
  const startRot = useMemo(
    () => new THREE.Euler(cfg.rest[0] + 1.45, cfg.rest[1] - 1.15, cfg.rest[2] + 0.95),
    [cfg],
  );
  const rest = useMemo(() => new THREE.Euler(...cfg.rest), [cfg]);
  const startPos = useMemo(
    () =>
      new THREE.Vector3(
        Math.sin(index * 1.47) * 1.32,
        Math.cos(index * 1.13) * 1.1,
        (index - 2.5) * 0.42,
      ),
    [index],
  );
  const progress = useRef(reduced ? 1 : 0);
  const spin = useRef(index * 0.7);

  useFrame((_, dt) => {
    const mesh = ref.current;
    if (!mesh) return;
    const clampedDt = Math.min(dt, 0.05);
    progress.current = THREE.MathUtils.damp(progress.current, 1, 3.4, clampedDt);
    const assemble = progress.current;
    mesh.scale.setScalar(THREE.MathUtils.lerp(0.2, 1, assemble));
    mesh.position.lerpVectors(startPos, ORIGIN, assemble);

    if (mode === 'converge') {
      mesh.rotation.x = THREE.MathUtils.damp(mesh.rotation.x, Math.PI / 2 + index * 0.035, 3.6, clampedDt);
      mesh.rotation.y = THREE.MathUtils.damp(mesh.rotation.y, 0.045 * index, 3.6, clampedDt);
      mesh.rotation.z = THREE.MathUtils.damp(mesh.rotation.z, index * 0.52, 3.6, clampedDt);
      return;
    }

    if (!reduced) spin.current += clampedDt;
    const x = THREE.MathUtils.lerp(startRot.x, rest.x, assemble);
    const y = THREE.MathUtils.lerp(startRot.y, rest.y, assemble);
    const z = THREE.MathUtils.lerp(startRot.z, rest.z, assemble);
    mesh.rotation.x = x + (reduced ? 0 : Math.sin(spin.current * cfg.speed[0]) * 0.1);
    mesh.rotation.y = y + (reduced ? 0 : spin.current * cfg.speed[1] * 0.28);
    mesh.rotation.z = z + (reduced ? 0 : Math.cos(spin.current * cfg.speed[2]) * 0.07);
  });

  return (
    <mesh ref={ref} geometry={geometry} rotation={cfg.rest as unknown as [number, number, number]}>
      <meshPhysicalMaterial
        color={cfg.color}
        metalness={1}
        roughness={cfg.metal}
        iridescence={0.72}
        iridescenceIOR={1.22}
        iridescenceThicknessRange={[80, 380]}
        clearcoat={1}
        clearcoatRoughness={0.12}
        envMapIntensity={1.8}
        reflectivity={1}
        specularIntensity={1}
      />
    </mesh>
  );
}

function Scene({
  mode,
  reduced,
  pointerRef,
  scrollProgressRef,
}: {
  mode: Mode;
  reduced: boolean;
  pointerRef: MutableRefObject<{ x: number; y: number }>;
  scrollProgressRef?: MutableRefObject<number>;
}) {
  const group = useRef<THREE.Group>(null);
  const geometry = useMemo(() => new THREE.TorusGeometry(1.04, 0.044, 28, 144), []);

  useEffect(() => {
    return () => {
      geometry.dispose();
    };
  }, [geometry]);

  useFrame((state, dt) => {
    if (!group.current) return;
    const clampedDt = Math.min(dt, 0.05);
    const t = reduced ? 0 : state.clock.elapsedTime;
    const scrollShift = reduced ? 0 : (scrollProgressRef?.current || 0) * 0.72;
    const tx = pointerRef.current.y * 0.2 + Math.sin(t * 0.22) * 0.035 + scrollShift * 0.35;
    const ty = pointerRef.current.x * 0.24 + t * 0.055 + scrollShift;
    group.current.rotation.x = THREE.MathUtils.damp(group.current.rotation.x, tx, 2.8, clampedDt);
    group.current.rotation.y = THREE.MathUtils.damp(group.current.rotation.y, ty, 2.8, clampedDt);
  });

  return (
    <>
      <ambientLight intensity={0.3} />
      <spotLight position={[4.2, 5.2, 3.2]} intensity={32} color="#f7f4ff" angle={0.42} penumbra={0.85} />
      <spotLight position={[-4.2, -2.2, 2.8]} intensity={18} color="#8d74e8" angle={0.55} penumbra={1} />
      <pointLight position={[0, 0.2, 2.6]} intensity={7} color="#cbb6ff" />
      <StudioEnvironment />
      <group ref={group}>
        {RINGS.map((_, i) => (
          <Ring key={i} index={i} mode={mode} reduced={reduced} geometry={geometry} />
        ))}
      </group>
    </>
  );
}

function Fallback({ compact }: { compact?: boolean }) {
  return (
    <div
      className={`sculpture-fallback ${compact ? 'compact' : ''}`}
      role="img"
      aria-label="Six interlocking metallic rings"
    >
      {Array.from({ length: 6 }).map((_, i) => (
        <span key={i} className={`fallback-ring r${i + 1}`} />
      ))}
    </div>
  );
}

export function OrbitalSculpture({
  compact = false,
  converge = false,
  scrollProgressRef,
}: {
  compact?: boolean;
  converge?: boolean;
  scrollProgressRef?: MutableRefObject<number>;
}) {
  const [webgl, setWebgl] = useState(true);
  const [inView, setInView] = useState(true);
  const stageRef = useRef<HTMLDivElement>(null);
  const pointerRef = useRef({ x: 0, y: 0 });
  const [mode, setMode] = useState<Mode>('assemble');
  const reduced =
    typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  useEffect(() => {
    try {
      const c = document.createElement('canvas');
      const gl = c.getContext('webgl2') || c.getContext('webgl');
      setWebgl(Boolean(gl));
    } catch {
      setWebgl(false);
    }
    const el = stageRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(
      ([entry]) => setInView(entry.isIntersecting),
      { threshold: 0.05 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (converge) {
      setMode('converge');
      return;
    }
    const t = window.setTimeout(() => setMode('idle'), reduced ? 0 : 1800);
    return () => window.clearTimeout(t);
  }, [converge, reduced]);

  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    if (compact || reduced) return;
    const r = e.currentTarget.getBoundingClientRect();
    pointerRef.current = {
      x: ((e.clientX - r.left) / r.width - 0.5) * 2,
      y: ((e.clientY - r.top) / r.height - 0.5) * 2,
    };
  };

  return (
    <div
      ref={stageRef}
      className={`sculpture-stage ${compact ? 'compact' : ''}`}
      onPointerMove={onMove}
      onPointerLeave={() => {
        pointerRef.current = { x: 0, y: 0 };
      }}
    >
      <div className="sculpture-glow" aria-hidden="true" />
      {webgl ? (
        <Canvas
          frameloop={inView && !reduced ? 'always' : 'demand'}
          dpr={[1, 1.5]}
          gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
          camera={{ position: [0, 0, compact ? 4.95 : 4.55], fov: 34 }}
          onCreated={({ gl }) => {
            gl.setClearColor(0x000000, 0);
            gl.toneMapping = THREE.ACESFilmicToneMapping;
            gl.toneMappingExposure = 1.05;
          }}
        >
          <Suspense fallback={null}>
            <Scene
              mode={converge ? 'converge' : mode}
              reduced={reduced}
              pointerRef={pointerRef}
              scrollProgressRef={scrollProgressRef}
            />
          </Suspense>
        </Canvas>
      ) : (
        <Fallback compact={compact} />
      )}
    </div>
  );
}
