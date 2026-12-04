import { useEffect, useId, useRef, useState } from 'react';
import type { RunLifecycle } from './Inspector';

const PHASE = {
  idle: 'idle',
  interpreting: 'interpreting',
  planning: 'planning',
  awaiting_approval: 'approval',
  executing: 'executing',
  verified: 'verified',
  already_satisfied: 'idle',
  clarification: 'resting',
  not_found: 'resting',
  blocked: 'failed',
  failed: 'failed',
  cancelled: 'resting',
} satisfies Record<RunLifecycle, string>;

export function StudioOrbit({ lifecycle }: { lifecycle: RunLifecycle }) {
  const id = useId();
  const svgRef = useRef<SVGSVGElement>(null);
  const [inView, setInView] = useState(false);
  const [visible, setVisible] = useState(() => !document.hidden);

  useEffect(() => {
    const node = svgRef.current;
    if (!node || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(([entry]) => setInView(entry.isIntersecting), { threshold: 0.2 });
    observer.observe(node);
    const updateVisibility = () => setVisible(!document.hidden);
    document.addEventListener('visibilitychange', updateVisibility);
    return () => {
      observer.disconnect();
      document.removeEventListener('visibilitychange', updateVisibility);
    };
  }, []);

  return (
    <svg
      ref={svgRef}
      className="studio-orbit"
      data-testid="studio-orbit"
      data-phase={PHASE[lifecycle]}
      data-in-view={inView}
      data-document-visible={visible}
      viewBox="0 0 224 112"
      width="224"
      height="112"
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id={id + '-chrome'} x1="0" y1="1" x2="1" y2="0" gradientUnits="objectBoundingBox">
          <stop stopColor="#5c4a7c" />
          <stop offset="0.43" stopColor="#b69af7" />
          <stop offset="0.66" stopColor="#e8e5f4" />
          <stop offset="1" stopColor="#755d9f" />
        </linearGradient>
        <radialGradient id={id + '-core'}>
          <stop stopColor="currentColor" stopOpacity="0.49" />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </radialGradient>
      </defs>
      <path className="studio-orbit-guide" d="M26 56h172M112 11v90" fill="none" stroke="currentColor" strokeDasharray="2 5" />
      <circle className="studio-orbit-core" cx="112" cy="56" r="29" fill={'url(#' + id + '-core)'} />
      <circle className="studio-orbit-mark" cx="112" cy="56" r="3" fill="currentColor" />
      <g className="studio-orbit-track" fill="none" stroke={'url(#' + id + '-chrome)'} strokeWidth="1.05">
        <ellipse cx="112" cy="56" rx="76" ry="21" transform="rotate(-24 112 56)" />
        <ellipse cx="112" cy="56" rx="74" ry="22" transform="rotate(25 112 56)" opacity="0.68" />
        <ellipse cx="112" cy="56" rx="66" ry="31" opacity="0.52" />
      </g>
      <g className="studio-orbit-track studio-orbit-signal">
        <circle cx="177" cy="56" r="2.4" fill="currentColor" />
        <circle cx="47" cy="56" r="1.6" fill="currentColor" opacity="0.5" />
      </g>
    </svg>
  );
}
