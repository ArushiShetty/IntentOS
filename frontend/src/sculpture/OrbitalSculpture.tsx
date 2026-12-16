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

/**
 * Nine interlocking obsidian-chrome and iris-tinted orbital rings centered coaxially
 * around the origin, forming the cohesive spherical armillary silhouette.
 */
const RINGS = [
  { rest: [1.18, 0.22, 0.08] as const, speed: [0.09, 0.045, 0.025] as const, color: '#e8e5f4', metal: 0.08, tier: 'outer' as const },
  { rest: [0.28, 1.22, 0.48] as const, speed: [0.04, 0.08, 0.055] as const, color: '#d9d3e7', metal: 0.1, tier: 'outer' as const },
  { rest: [0.72, 0.38, 1.15] as const, speed: [0.07, 0.03, 0.075] as const, color: '#c4b4ef', metal: 0.13, tier: 'outer' as const },
  { rest: [0.42, 0.92, 0.18] as const, speed: [0.045, 0.07, 0.035] as const, color: '#f0edf5', metal: 0.07, tier: 'outer' as const },
  { rest: [1.08, 0.78, 0.62] as const, speed: [0.06, 0.04, 0.09] as const, color: '#b69af7', metal: 0.15, tier: 'outer' as const },
  { rest: [0.18, 0.52, 1.28] as const, speed: [0.03, 0.075, 0.05] as const, color: '#d8c9ff', metal: 0.11, tier: 'outer' as const },
  // Three additional interlocking inner/axial chrome-iris rings requested for homepage depth
  { rest: [1.46, 0.44, 0.92] as const, speed: [0.05, 0.065, 0.04] as const, color: '#e0daf0', metal: 0.09, tier: 'inner' as const },
  { rest: [0.64, 1.48, 0.32] as const, speed: [0.055, 0.038, 0.07] as const, color: '#9e82e8', metal: 0.14, tier: 'inner' as const },
  { rest: [0.96, 0.16, 1.44] as const, speed: [0.035, 0.06, 0.05] as const, color: '#d2c9e8', metal: 0.1, tier: 'inner' as const },
];

function detectAdaptiveQuality(compact: boolean): { lowPower: boolean; maxDpr: number; ringCount: number } {
  if (typeof navigator === 'undefined') {
    return { lowPower: false, maxDpr: compact ? 1.1 : 1.2, ringCount: RINGS.length };
  }
  const cores = navigator.hardwareConcurrency || 8;
  const mem = (navigator as unknown as { deviceMemory?: number }).deviceMemory || 8;
  const isNarrow = typeof window !== 'undefined' && window.innerWidth < 768;
  const lowPower = cores <= 4 || mem <= 4 || isNarrow;
  return {
    lowPower,
    maxDpr: lowPower ? 1.1 : compact ? 1.1 : 1.2,
    ringCount: compact || lowPower ? 6 : RINGS.length,
  };
}

/**
 * Pure Three.js studio environment cubemap built via PMREMGenerator.
 * Eliminates external HDR fetches while keeping rich specular contrast on chrome rings.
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
      { pos: [0, 6.2, 1.5], rot: [Math.PI / 2, 0, 0], scale: [10, 6, 1], color: '#ffffff' },
      { pos: [5.5, 3.2, 3.6], rot: [0, -Math.PI / 3, 0], scale: [6.5, 7, 1], color: '#f4f0ff' },
      { pos: [-5.8, -0.8, 3.2], rot: [0, Math.PI / 2.6, 0], scale: [7, 5.5, 1], color: '#9c7ef5' },
      { pos: [0, 2.5, -6.2], rot: [0.25, 0, 0], scale: [11, 3.4, 1], color: '#dcd4f2' },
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
  material,
}: {
  index: number;
  mode: Mode;
  reduced: boolean;
  geometry: THREE.TorusGeometry;
  material: THREE.Material;
}) {
  const ref = useRef<THREE.Mesh>(null);
  const cfg = RINGS[index];
  const startRot = useMemo(
    () => new THREE.Euler(cfg.rest[0] + 0.55, cfg.rest[1] - 0.45, cfg.rest[2] + 0.35),
    [cfg],
  );
  const rest = useMemo(() => new THREE.Euler(...cfg.rest), [cfg]);
  const startPos = useMemo(
    () =>
      new THREE.Vector3(
        Math.sin(index * 1.47) * 0.14,
        Math.cos(index * 1.13) * 0.12,
        (index - 4) * 0.04,
      ),
    [index],
  );
  const progress = useRef(reduced ? 1 : 0.25);
  const spin = useRef(index * 0.7);

  useFrame((_, dt) => {
    const mesh = ref.current;
    if (!mesh) return;
    const clampedDt = Math.min(dt, 0.05);
    progress.current = THREE.MathUtils.damp(progress.current, 1, 5.8, clampedDt);
    const assemble = progress.current;
    mesh.scale.setScalar(THREE.MathUtils.lerp(0.84, 1, assemble));
    mesh.position.lerpVectors(startPos, ORIGIN, assemble);

    if (mode === 'converge') {
      mesh.rotation.x = THREE.MathUtils.damp(mesh.rotation.x, index * 0.012, 10, clampedDt);
      mesh.rotation.y = THREE.MathUtils.damp(mesh.rotation.y, THREE.MathUtils.degToRad(88), 10, clampedDt);
      mesh.rotation.z = THREE.MathUtils.damp(mesh.rotation.z, 0, 10, clampedDt);
      return;
    }

    if (!reduced) spin.current += clampedDt;
    const x = THREE.MathUtils.lerp(startRot.x, rest.x, assemble);
    const y = THREE.MathUtils.lerp(startRot.y, rest.y, assemble);
    const z = THREE.MathUtils.lerp(startRot.z, rest.z, assemble);
    mesh.rotation.x = x + (reduced ? 0 : Math.sin(spin.current * cfg.speed[0]) * 0.08);
    mesh.rotation.y = y + (reduced ? 0 : -spin.current * cfg.speed[1] * 0.24);
    mesh.rotation.z = z + (reduced ? 0 : Math.cos(spin.current * cfg.speed[2]) * 0.06);
  });

  return (
    <mesh
      ref={ref}
      geometry={geometry}
      material={material}
      rotation={cfg.rest as unknown as [number, number, number]}
    />
  );
}

function Scene({
  mode,
  reduced,
  lowPower,
  ringCount,
  pointerRef,
  scrollProgressRef,
}: {
  mode: Mode;
  reduced: boolean;
  lowPower: boolean;
  ringCount: number;
  pointerRef: MutableRefObject<{ x: number; y: number }>;
  scrollProgressRef?: MutableRefObject<number>;
}) {
  const group = useRef<THREE.Group>(null);
  const elapsedRef = useRef(0);
  const geometries = useMemo(
    () => ({
      outer: new THREE.TorusGeometry(1.06, 0.043, lowPower ? 12 : 18, lowPower ? 60 : 88),
      inner: new THREE.TorusGeometry(0.93, 0.036, lowPower ? 12 : 16, lowPower ? 56 : 80),
    }),
    [lowPower],
  );

  // Pool materials so multiple rings never compile duplicate shader programs
  const materials = useMemo(() => {
    return RINGS.slice(0, ringCount).map((cfg) =>
      lowPower
        ? new THREE.MeshStandardMaterial({
            color: cfg.color,
            metalness: 0.96,
            roughness: cfg.metal + 0.04,
            envMapIntensity: 1.75,
          })
        : new THREE.MeshPhysicalMaterial({
            color: cfg.color,
            metalness: 1,
            roughness: cfg.metal,
            iridescence: 0.65,
            iridescenceIOR: 1.22,
            iridescenceThicknessMinimum: 80,
            iridescenceThicknessMaximum: 360,
            clearcoat: 0.85,
            clearcoatRoughness: 0.14,
            envMapIntensity: 1.8,
            reflectivity: 1,
            specularIntensity: 1,
          }),
    );
  }, [lowPower, ringCount]);

  useEffect(() => {
    return () => {
      geometries.outer.dispose();
      geometries.inner.dispose();
      materials.forEach((m) => m.dispose());
    };
  }, [geometries, materials]);

  useFrame((_, dt) => {
    if (!group.current) return;
    const clampedDt = Math.min(dt, 0.05);
    if (!reduced) {
      elapsedRef.current += clampedDt;
    }
    const t = reduced ? 0 : elapsedRef.current;
    const scrollShift = reduced ? 0 : (scrollProgressRef?.current || 0) * 0.42;
    const tx = pointerRef.current.y * 0.14 + Math.sin(t * 0.2) * 0.03 + scrollShift * 0.25;
    const ty = mode === 'converge' ? 0 : pointerRef.current.x * 0.42 - t * 0.10 + scrollShift;
    group.current.rotation.x = THREE.MathUtils.damp(group.current.rotation.x, mode === 'converge' ? 0 : tx, mode === 'converge' ? 10 : 2.8, clampedDt);
    group.current.rotation.y = THREE.MathUtils.damp(group.current.rotation.y, ty, mode === 'converge' ? 10 : 2.8, clampedDt);
  });

  return (
    <>
      <ambientLight intensity={0.32} />
      <directionalLight position={[4.2, 5.2, 3.2]} intensity={3.1} color="#f7f4ff" />
      <directionalLight position={[-4.2, -2.2, 2.8]} intensity={1.85} color="#8d74e8" />
      <pointLight position={[0, 0.2, 2.8]} intensity={6.5} color="#cbb6ff" />
      <StudioEnvironment />
      <group ref={group}>
        {RINGS.slice(0, ringCount).map((cfg, i) => (
          <Ring
            key={i}
            index={i}
            mode={mode}
            reduced={reduced}
            geometry={cfg.tier === 'inner' ? geometries.inner : geometries.outer}
            material={materials[i]}
          />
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
      aria-label="Interlocking metallic orbital rings"
    >
      {Array.from({ length: 6 }).map((_, i) => (
        <span key={i} className={`fallback-ring r${i + 1}`} />
      ))}
    </div>
  );
}

function RenderBudget({ active, onReady, onOverBudget }: { active: boolean; onReady: () => void; onOverBudget: () => void }) {
  const ready = useRef(false);
  const samples = useRef({ warmup: 0, slow: 0 });
  useEffect(() => {
    samples.current = { warmup: 0, slow: 0 };
  }, [active]);

  useFrame((_, delta) => {
    if (!ready.current) {
      ready.current = true;
      onReady();
    }
    if (!active) return;
    if (samples.current.warmup < 6) {
      samples.current.warmup += 1;
      return;
    }
    samples.current.slow = delta > 0.05 ? samples.current.slow + 1 : 0;
    if (samples.current.slow === 8) onOverBudget();
  });

  return null;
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
  const [webgl, setWebgl] = useState(false);
  const [webglReady, setWebglReady] = useState(false);
  const [economyMode, setEconomyMode] = useState(false);
  const [inView, setInView] = useState(true);
  const [tabVisible, setTabVisible] = useState(
    () => typeof document === 'undefined' || document.visibilityState === 'visible',
  );
  const stageRef = useRef<HTMLDivElement>(null);
  const pointerRef = useRef({ x: 0, y: 0 });
  const [mode, setMode] = useState<Mode>('assemble');
  const reduced =
    typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const quality = useMemo(() => detectAdaptiveQuality(compact), [compact]);
  const lowPower = economyMode || quality.lowPower;

  useEffect(() => {
    try {
      const c = document.createElement('canvas');
      const gl = c.getContext('webgl2');
      setWebgl(Boolean(gl));
      gl?.getExtension('WEBGL_lose_context')?.loseContext();
    } catch {
      setWebgl(false);
    }

    const onVisibility = () => setTabVisible(document.visibilityState === 'visible');
    document.addEventListener('visibilitychange', onVisibility);

    const el = stageRef.current;
    let io: IntersectionObserver | null = null;
    if (el && typeof IntersectionObserver !== 'undefined') {
      io = new IntersectionObserver(
        ([entry]) => setInView(entry.isIntersecting),
        { threshold: 0.06 },
      );
      io.observe(el);
    }

    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      io?.disconnect();
    };
  }, []);

  useEffect(() => {
    if (converge) {
      setMode('converge');
      return;
    }
    const t = window.setTimeout(() => setMode('idle'), reduced ? 0 : 950);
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

  const activeLoop = inView && tabVisible && !reduced;

  return (
    <div
      ref={stageRef}
      className={`sculpture-stage ${compact ? 'compact' : ''}`}
      onPointerDown={onMove}
      onPointerMove={onMove}
      onPointerLeave={() => {
        pointerRef.current = { x: 0, y: 0 };
      }}
    >
      <div className="sculpture-glow" aria-hidden="true" />
      {!compact && (!webgl || !webglReady) && (
        <img className="orbit-still orbit-still-overlay" src="/orbit-still.png" width="540" height="460" alt="" />
      )}
      {webgl ? (
        <Canvas
          frameloop={activeLoop ? 'always' : 'demand'}
          dpr={economyMode ? [0.75, 0.85] : [1, quality.maxDpr]}
          gl={{
            antialias: !quality.lowPower,
            alpha: true,
            powerPreference: quality.lowPower ? 'low-power' : 'high-performance',
          }}
          camera={{ position: [0, 0, compact ? 4.85 : 4.45], fov: 34 }}
          onCreated={({ gl }) => {
            gl.setClearColor(0x000000, 0);
            gl.toneMapping = THREE.ACESFilmicToneMapping;
            gl.toneMappingExposure = 1.08;
            const canvas = gl.domElement;
            const onLost = (ev: Event) => {
              ev.preventDefault();
              setWebglReady(false);
              setWebgl(false);
            };
            canvas.addEventListener('webglcontextlost', onLost, { once: true });
          }}
        >
          <RenderBudget
            active={activeLoop && !economyMode}
            onReady={() => setWebglReady(true)}
            onOverBudget={() => setEconomyMode(true)}
          />
          <Suspense fallback={null}>
            <Scene
              mode={converge ? 'converge' : mode}
              reduced={reduced}
              lowPower={lowPower}
              ringCount={economyMode ? 6 : quality.ringCount}
              pointerRef={pointerRef}
              scrollProgressRef={scrollProgressRef}
            />
          </Suspense>
        </Canvas>
      ) : (
        compact && <Fallback compact />
      )}
    </div>
  );
}
