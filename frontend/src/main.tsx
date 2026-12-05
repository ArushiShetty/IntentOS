import React from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './App';
import './styles.css';

function PointerGlow() {
  const glow = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    const element = glow.current;
    if (!element) return;
    const media = window.matchMedia('(any-hover: hover) and (any-pointer: fine) and (prefers-reduced-motion: no-preference)');
    let frame = 0;
    let x = 0;
    let y = 0;
    function hide() {
      cancelAnimationFrame(frame);
      frame = 0;
      element?.removeAttribute('data-visible');
    }
    function move(event: PointerEvent) {
      if (!media.matches || event.pointerType !== 'mouse') return hide();
      x = event.clientX;
      y = event.clientY;
      if (!frame) frame = requestAnimationFrame(() => {
        frame = 0;
        element!.style.transform = `translate3d(${x}px, ${y}px, 0)`;
        element!.setAttribute('data-visible', '');
      });
    }
    window.addEventListener('pointermove', move, { passive: true });
    document.documentElement.addEventListener('pointerleave', hide);
    window.addEventListener('blur', hide);
    window.addEventListener('keydown', hide);
    media.addEventListener('change', hide);
    return () => {
      hide();
      window.removeEventListener('pointermove', move);
      document.documentElement.removeEventListener('pointerleave', hide);
      window.removeEventListener('blur', hide);
      window.removeEventListener('keydown', hide);
      media.removeEventListener('change', hide);
    };
  }, []);

  return <div ref={glow} aria-hidden="true" className="site-pointer-glow" />;
}

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
    <PointerGlow />
  </React.StrictMode>,
);
