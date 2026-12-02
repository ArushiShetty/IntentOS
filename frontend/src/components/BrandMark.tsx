interface BrandMarkProps {
  variant?: 'flat' | 'chrome';
  size?: number;
  className?: string;
}

/**
 * IntentOS rounded forward-motion double-chevron (>>) brand mark.
 * Uses flat colors for UI/favicon clarity and optional chrome gradient for hero usage.
 */
export function BrandMark({ variant = 'flat', size = 28, className }: BrandMarkProps) {
  if (variant === 'chrome') {
    return (
      <svg
        width={size}
        height={size}
        viewBox="0 0 160 120"
        fill="none"
        aria-hidden="true"
        className={className}
      >
        <defs>
          <linearGradient id="intentos-chrome-lead" x1="16" y1="12" x2="96" y2="108" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#625574" />
            <stop offset="45%" stopColor="#B69AF7" />
            <stop offset="85%" stopColor="#D9D3E7" />
            <stop offset="100%" stopColor="#FFB695" />
          </linearGradient>
          <linearGradient id="intentos-chrome-front" x1="56" y1="12" x2="144" y2="108" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#F0EDF5" />
            <stop offset="35%" stopColor="#D9D3E7" />
            <stop offset="70%" stopColor="#B69AF7" />
            <stop offset="100%" stopColor="#7FE7FF" />
          </linearGradient>
        </defs>
        <rect x="6" y="6" width="148" height="108" rx="24" fill="#110E18" stroke="#292234" strokeWidth="2" />
        <path
          d="M36 30L68 60L36 90"
          stroke="url(#intentos-chrome-lead)"
          strokeWidth="16"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M78 30L110 60L78 90"
          stroke="url(#intentos-chrome-front)"
          strokeWidth="16"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="126" cy="60" r="6" fill="#7FE7FF" />
      </svg>
    );
  }

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <rect width="32" height="32" rx="8" fill="#110E18" stroke="#292234" strokeWidth="1.5" />
      <path
        d="M8.5 9.5L15 16L8.5 22.5"
        stroke="#B69AF7"
        strokeWidth="3.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M16.5 9.5L23 16L16.5 22.5"
        stroke="#F0EDF5"
        strokeWidth="3.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
