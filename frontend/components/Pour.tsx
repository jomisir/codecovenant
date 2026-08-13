'use client';

/**
 * The pour, once, on first load.
 *
 * A jebena tilts and beans fall from the spout, landing as the first row of
 * cards settles. Under 1.2 seconds, and skipped entirely — not shortened —
 * when prefers-reduced-motion is set.
 *
 * Deliberately not a physics engine and not a particle system: a handful of
 * bean shapes on staggered delays along a curve. A clean pour beats a
 * half-finished simulation, and a half-finished one looks cheap on a projector.
 *
 * It also runs once per session, not once per navigation. Watching the logo
 * pour every time you click back is charming exactly once.
 */

import { useEffect, useState } from 'react';

import { JebenaMark } from './Logo';

const BEANS = [
  { x: -18, y: 132, r: 200, delay: 0.34 },
  { x: 6, y: 148, r: -160, delay: 0.42 },
  { x: 30, y: 138, r: 240, delay: 0.5 },
  { x: -6, y: 156, r: -220, delay: 0.58 },
  { x: 22, y: 150, r: 180, delay: 0.66 },
];

const SEEN_KEY = 'jbn.pour.seen';

export function Pour({ size = 132 }: { size?: number }) {
  const [play, setPlay] = useState(false);

  useEffect(() => {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) return;
    if (sessionStorage.getItem(SEEN_KEY)) return;
    sessionStorage.setItem(SEEN_KEY, '1');
    setPlay(true);
  }, []);

  return (
    <div
      style={{
        position: 'relative',
        width: size,
        height: (size * 214) / 200,
        color: 'var(--fg)',
      }}
    >
      <JebenaMark size={size} animate={play} title="Jebena Link" />
      {play
        ? BEANS.map((bean, index) => (
            <span
              key={index}
              className="bean"
              style={
                {
                  left: `${size * 0.7}px`,
                  top: `${size * 0.68}px`,
                  '--bean-x': `${bean.x}px`,
                  '--bean-y': `${bean.y}px`,
                  '--bean-r': `${bean.r}deg`,
                  animationDelay: `${bean.delay}s`,
                } as React.CSSProperties
              }
            />
          ))
        : null}
    </div>
  );
}
