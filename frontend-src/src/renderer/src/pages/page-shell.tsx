import type { ReactNode } from "react";

export interface HeroPill {
  label: string;
  value: ReactNode;
  accent?: "cyan" | "amber" | "violet";
}

/** Immersive starry-night banner header shared across workspace pages. */
export function PageShell({
  art,
  eyebrow,
  title,
  subtitle,
  pills,
  actions,
  children,
}: {
  art: string;
  eyebrow?: string;
  title: string;
  subtitle?: string;
  pills?: HeroPill[];
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="xp-page">
      <header
        className="xp-hero"
        style={{ backgroundImage: `url(${art})` }}
      >
        <div className="xp-hero-scrim" aria-hidden="true" />
        <div className="xp-hero-inner">
          <div className="xp-hero-copy">
            {eyebrow && <span className="xp-eyebrow">{eyebrow}</span>}
            <h1>{title}</h1>
            {subtitle && <p>{subtitle}</p>}
            {pills && pills.length > 0 && (
              <div className="xp-pills">
                {pills.map((p) => (
                  <span
                    key={p.label}
                    className={`xp-pill${p.accent ? ` is-${p.accent}` : ""}`}
                  >
                    <small>{p.label}</small>
                    <strong>{p.value}</strong>
                  </span>
                ))}
              </div>
            )}
          </div>
          {actions && <div className="xp-hero-actions">{actions}</div>}
        </div>
      </header>
      <div className="xp-page-body">{children}</div>
    </div>
  );
}
