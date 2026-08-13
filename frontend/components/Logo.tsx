/**
 * The jebena mark, inline.
 *
 * Inline rather than an <img> so it inherits `currentColor` and animates. The
 * geometry matches brand/jebena-mark.svg — change one and change the other.
 */

type Props = {
  size?: number;
  /** Runs the pour once. Skipped entirely under prefers-reduced-motion. */
  animate?: boolean;
  className?: string;
  title?: string;
};

export function JebenaMark({ size = 32, animate = false, className, title }: Props) {
  return (
    <svg
      viewBox="0 0 200 214"
      width={size}
      height={(size * 214) / 200}
      role={title ? 'img' : 'presentation'}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      className={[animate ? 'pour-mark' : '', className].filter(Boolean).join(' ')}
      style={{ transformOrigin: '68px 102px' }}
    >
      {title ? <title>{title}</title> : null}
      <g fill="currentColor" stroke="currentColor" strokeLinecap="round">
        <path d="M 66,62 C 38,28 6,48 22,88" fill="none" strokeWidth="15" />
        <path d="M 88,74 C 104,54 122,44 140,38" fill="none" strokeWidth="26" />
        <path d="M 102,106 C 128,110 141,124 141,140" fill="none" strokeWidth="17" />
        <circle cx="68" cy="102" r="42" stroke="none" />
        <ellipse cx="152" cy="38" rx="23" ry="14" transform="rotate(-22 152 38)" stroke="none" />
        <path d="M 157,25 L 181,6 L 172,32 Z" stroke="none" />
      </g>
      <g fill="currentColor">
        <path className="pour-stream" d="M 136,138 L 146,138 L 146,181 L 136,181 Z" />
      </g>
      <g fill="currentColor" fillRule="evenodd">
        <path
          d="M 110,176 L 172,176 L 165,200 C 163,207 158,210 152,210 L 130,210
             C 124,210 119,207 117,200 Z
             M 119,186 L 132,186 L 125.5,200 Z
             M 135,186 L 148,186 L 141.5,200 Z
             M 151,186 L 164,186 L 157.5,200 Z"
        />
      </g>
    </svg>
  );
}

/** Mark plus wordmark. `Jebena` in the display face, `LINK` spaced beneath. */
export function Wordmark({ size = 30, animate = false }: { size?: number; animate?: boolean }) {
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '0.6rem',
        color: 'var(--fg)',
      }}
    >
      <JebenaMark size={size} animate={animate} />
      <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1 }}>
        <span
          style={{
            fontFamily: 'var(--font-display)',
            fontWeight: 700,
            fontSize: `${size * 0.72}px`,
            letterSpacing: '-0.02em',
          }}
        >
          Jebena
        </span>
        <span
          style={{
            fontFamily: 'var(--font-body)',
            fontSize: `${size * 0.3}px`,
            letterSpacing: '0.42em',
            color: 'var(--fg-muted)',
            marginTop: '0.18em',
            textTransform: 'uppercase',
          }}
        >
          Link
        </span>
      </span>
    </span>
  );
}
