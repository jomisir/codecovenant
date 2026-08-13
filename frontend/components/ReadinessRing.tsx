/**
 * The readiness ring — the loudest element on a card.
 *
 * Filled arc in --accent, the gap in --alert. That is the whole argument about
 * information quality rendered as one shape: a company with gaps is visibly,
 * uncomfortably red-flecked, a complete one is calm.
 *
 * The gap is drawn even at 100% (as a zero-length arc) so the two states are
 * the same shape rather than two different components.
 */

type Props = {
  value: number;
  size?: number;
  label?: string;
  showValue?: boolean;
};

export function ReadinessRing({ value, size = 68, label, showValue = true }: Props) {
  const clamped = Math.max(0, Math.min(100, Math.round(value)));
  const stroke = size < 50 ? 5 : 7;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const filled = (clamped / 100) * circumference;

  return (
    <div
      style={{
        display: 'inline-flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: '0.25rem',
      }}
    >
      <div style={{ position: 'relative', width: size, height: size }}>
        <svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          role="img"
          aria-label={`${label ?? 'Readiness'}: ${clamped} out of 100`}
          style={{ transform: 'rotate(-90deg)' }}
        >
          {/* The gap: what is not known about this company. */}
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="var(--alert)"
            strokeWidth={stroke}
            opacity={clamped >= 100 ? 0 : 0.32}
          />
          {/* What is known. */}
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="var(--accent)"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${filled} ${circumference - filled}`}
          />
        </svg>
        {showValue ? (
          <span
            className="num"
            style={{
              position: 'absolute',
              inset: 0,
              display: 'grid',
              placeItems: 'center',
              fontSize: size < 50 ? 'var(--step-0)' : 'var(--step-1)',
              fontWeight: 500,
              color: clamped >= 70 ? 'var(--accent)' : 'var(--fg)',
            }}
          >
            {clamped}
          </span>
        ) : null}
      </div>
      {label ? (
        <span className="label" style={{ fontSize: '0.6875rem' }}>
          {label}
        </span>
      ) : null}
    </div>
  );
}

/** Linear variant for campaign progress. */
export function ProgressBar({
  value,
  label,
}: {
  value: number;
  label?: string;
}) {
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div
      role="progressbar"
      aria-valuenow={Math.round(clamped)}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={label ?? 'Progress'}
      style={{
        height: 8,
        borderRadius: 999,
        background: 'color-mix(in srgb, var(--fg) 10%, transparent)',
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          width: `${clamped}%`,
          height: '100%',
          borderRadius: 999,
          background: 'linear-gradient(90deg, var(--accent), var(--accent-bright))',
          transition: 'width 0.4s ease',
        }}
      />
    </div>
  );
}
