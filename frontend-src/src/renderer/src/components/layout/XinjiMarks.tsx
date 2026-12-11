/** Bespoke brand mark & feature emblems for Xinji (心迹). */

export function XinjiLogoMark({ size = 40 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 48 48"
      fill="none"
      aria-hidden="true"
      className="xp-brand-svg"
    >
      <defs>
        <linearGradient id="xjLogoGrad" x1="6" y1="6" x2="42" y2="42" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="var(--xp-amber)" />
          <stop offset="58%" stopColor="var(--xp-accent)" />
          <stop offset="100%" stopColor="var(--xp-violet)" />
        </linearGradient>
        <radialGradient id="xjLogoGlow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="var(--xp-amber)" stopOpacity="0.34" />
          <stop offset="70%" stopColor="var(--xp-violet)" stopOpacity="0.10" />
          <stop offset="100%" stopColor="var(--xp-violet)" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* Soft ambient medallion aura */}
      <circle cx="24" cy="24" r="22" fill="url(#xjLogoGlow)" />

      {/* Outer tilted emotional orbit arc */}
      <ellipse
        cx="24"
        cy="24.5"
        rx="18.5"
        ry="11.5"
        transform="rotate(-28 24 24.5)"
        stroke="url(#xjLogoGrad)"
        strokeWidth="1.5"
        strokeOpacity="0.55"
        strokeDasharray="68 18"
        strokeLinecap="round"
      />

      {/* Continuous calligraphic heart-trace ("心迹") */}
      <path
        d="M24 35.5C24 35.5 11.5 27.6 11.5 18.8C11.5 14.4 14.9 11.5 18.8 11.5C21.3 11.5 23.1 12.9 24 14.8C24.9 12.9 26.7 11.5 29.2 11.5C33.1 11.5 36.5 14.4 36.5 18.8C36.5 22.8 33.9 26.5 30.3 29.8"
        stroke="url(#xjLogoGrad)"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* Subtle emotional heartbeat / trajectory wave inside */}
      <path
        d="M15.8 22.2C18.2 22.2 19.3 19.4 21.1 19.4C22.9 19.4 23.8 25.1 25.9 25.1C27.8 25.1 29.2 21.6 31.6 21.6"
        stroke="url(#xjLogoGrad)"
        strokeWidth="1.75"
        strokeLinecap="round"
        opacity="0.88"
      />

      {/* Luminous 4-point star marking the trace inflection */}
      <path
        d="M35.5 10.5L36.7 13.7L39.9 14.9L36.7 16.1L35.5 19.3L34.3 16.1L31.1 14.9L34.3 13.7L35.5 10.5Z"
        fill="var(--xp-amber)"
        className="xp-brand-spark"
      />
      <circle cx="24" cy="35.5" r="2.1" fill="var(--xp-violet)" />
    </svg>
  );
}

export function PillarEmblem({ variant }: { variant: "step" | "boundary" | "multi" }) {
  if (variant === "step") {
    // 记得你的每一步: Crescent moon + emotional trajectory constellation curve
    return (
      <svg width="46" height="46" viewBox="0 0 48 48" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id="xjStepGrad" x1="6" y1="8" x2="42" y2="40" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FAD490" />
            <stop offset="100%" stopColor="#E07E4A" />
          </linearGradient>
        </defs>
        <circle cx="24" cy="24" r="20" fill="var(--xp-amber-soft)" />
        {/* Crescent moon */}
        <path
          d="M27.8 11.8C22.9 12.2 19 16.3 19 21.3C19 26.6 23.3 30.8 28.6 30.8C31.3 30.8 33.7 29.7 35.4 27.9C32.4 28.5 29.1 27.5 26.9 25.1C24.5 22.5 24.4 18.6 26.5 15.8C27.1 15 27.6 13.5 27.8 11.8Z"
          fill="url(#xjStepGrad)"
          fillOpacity="0.28"
          stroke="url(#xjStepGrad)"
          strokeWidth="1.7"
          strokeLinejoin="round"
        />
        {/* Rising mood trajectory line */}
        <path
          d="M10.5 33.5C15.5 32.8 17.8 27.2 22.4 26.8C27 26.4 29.4 22.4 36.8 18.5"
          stroke="url(#xjStepGrad)"
          strokeWidth="2.1"
          strokeLinecap="round"
        />
        <circle cx="11.5" cy="33.2" r="2.2" fill="var(--xp-amber)" />
        <circle cx="22.4" cy="26.8" r="2.5" fill="var(--xp-amber)" />
        <circle cx="36.5" cy="18.6" r="3" fill="var(--xp-amber)" />
        <circle cx="36.5" cy="18.6" r="5.5" stroke="var(--xp-amber)" strokeOpacity="0.35" strokeWidth="1.2" />
      </svg>
    );
  }

  if (variant === "boundary") {
    // 温柔且有边界的陪伴: Protective concentric sanctuary arcs cradling a warm heart
    return (
      <svg width="46" height="46" viewBox="0 0 48 48" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id="xjBoundGrad" x1="8" y1="8" x2="40" y2="40" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#C7B2FF" />
            <stop offset="100%" stopColor="#856AC9" />
          </linearGradient>
        </defs>
        <circle cx="24" cy="24" r="20" fill="var(--xp-violet-soft)" />
        {/* Gentle boundary arcs (open, breathable, non-intrusive) */}
        <path
          d="M11.5 22.5C12.2 15.4 17.5 10.5 24 10.5C30.5 10.5 35.8 15.4 36.5 22.5"
          stroke="url(#xjBoundGrad)"
          strokeWidth="1.7"
          strokeLinecap="round"
          strokeDasharray="4 4"
        />
        <path
          d="M36.2 27.2C34.8 33.1 29.9 37.5 24 37.5C18.1 37.5 13.2 33.1 11.8 27.2"
          stroke="url(#xjBoundGrad)"
          strokeWidth="1.8"
          strokeLinecap="round"
        />
        {/* Inner glowing heart core */}
        <path
          d="M24 31.2C24 31.2 16.5 26.5 16.5 21.3C16.5 18.6 18.6 16.8 21 16.8C22.5 16.8 23.5 17.6 24 18.7C24.5 17.6 25.5 16.8 27 16.8C29.4 16.8 31.5 18.6 31.5 21.3C31.5 26.5 24 31.2 24 31.2Z"
          fill="url(#xjBoundGrad)"
          fillOpacity="0.34"
          stroke="url(#xjBoundGrad)"
          strokeWidth="1.8"
          strokeLinejoin="round"
        />
        <circle cx="24" cy="10.5" r="2" fill="var(--xp-amber)" />
      </svg>
    );
  }

  // 多视角的细腻理解: Interlocking multi-perspective resonance rings + warm center spark
  return (
    <svg width="46" height="46" viewBox="0 0 48 48" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="xjMultiA" x1="8" y1="8" x2="38" y2="38" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="var(--xp-amber)" />
          <stop offset="100%" stopColor="var(--xp-violet)" />
        </linearGradient>
      </defs>
      <circle cx="24" cy="24" r="20" fill="var(--xp-accent-soft)" />
      {/* Three orbiting perspectives */}
      <circle
        cx="21"
        cy="20.5"
        r="9.5"
        fill="var(--xp-amber)"
        fillOpacity="0.12"
        stroke="url(#xjMultiA)"
        strokeWidth="1.6"
      />
      <circle
        cx="28.5"
        cy="21.5"
        r="9"
        fill="var(--xp-violet)"
        fillOpacity="0.14"
        stroke="var(--xp-violet)"
        strokeWidth="1.5"
      />
      <circle
        cx="24.2"
        cy="28.8"
        r="8.8"
        fill="var(--xp-cyan)"
        fillOpacity="0.12"
        stroke="var(--xp-cyan)"
        strokeWidth="1.5"
      />
      {/* Central resonance spark */}
      <path
        d="M24.2 19.6L25.2 22.4L28 23.4L25.2 24.4L24.2 27.2L23.2 24.4L20.4 23.4L23.2 22.4L24.2 19.6Z"
        fill="var(--xp-amber)"
      />
    </svg>
  );
}
