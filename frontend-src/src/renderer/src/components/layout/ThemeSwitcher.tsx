import { FiMoon, FiSun } from "react-icons/fi";
import {
  THEME_META,
  useAppTheme,
  type AppTheme,
} from "@/context/theme-context";

interface ThemeSwitcherProps {
  variant?: "pill" | "rail" | "cards";
}

/** Shared dual-theme switcher for login header, nav rail, and settings page. */
export function ThemeSwitcher({ variant = "pill" }: ThemeSwitcherProps) {
  const { theme, setTheme, toggleTheme } = useAppTheme();

  if (variant === "rail") {
    const nextTheme: AppTheme = theme === "starry" ? "morning" : "starry";
    const nextMeta = THEME_META[nextTheme];
    return (
      <button
        type="button"
        className="xp-rail-theme"
        title={`切换为${nextMeta.name}`}
        aria-label={`当前${THEME_META[theme].name}，点击切换为${nextMeta.name}`}
        onClick={toggleTheme}
      >
        {theme === "starry" ? (
          <FiSun aria-hidden="true" />
        ) : (
          <FiMoon aria-hidden="true" />
        )}
        <span className="xp-rail-theme-label">
          {THEME_META[nextTheme].shortName}
        </span>
      </button>
    );
  }

  if (variant === "cards") {
    return (
      <div
        className="xp-theme-cards"
        role="radiogroup"
        aria-label="选择心迹界面配色"
      >
        {(["starry", "morning"] as AppTheme[]).map((key) => {
          const meta = THEME_META[key];
          const active = theme === key;
          return (
            <button
              key={key}
              type="button"
              role="radio"
              aria-checked={active}
              className={`xp-theme-card is-${key}${active ? " is-active" : ""}`}
              onClick={() => setTheme(key)}
            >
              <div className="xp-theme-preview" aria-hidden="true">
                <span className="xp-theme-preview-rail" />
                <span className="xp-theme-preview-body">
                  <span className="xp-theme-preview-bar" />
                  <span className="xp-theme-preview-cards">
                    <i />
                    <i />
                  </span>
                </span>
              </div>
              <strong className="xp-theme-card-name">{meta.name}</strong>
            </button>
          );
        })}
      </div>
    );
  }

  return (
    <div
      className="xp-theme-pill"
      role="group"
      aria-label="切换心迹界面配色"
    >
      <button
        type="button"
        className="xp-theme-pill-btn"
        aria-pressed={theme === "starry"}
        onClick={() => setTheme("starry")}
      >
        <span className="xp-theme-pill-icon" aria-hidden="true">
          ✦
        </span>
        <span>{THEME_META.starry.name}</span>
      </button>
      <button
        type="button"
        className="xp-theme-pill-btn"
        aria-pressed={theme === "morning"}
        onClick={() => setTheme("morning")}
      >
        <span className="xp-theme-pill-sun" aria-hidden="true" />
        <span>{THEME_META.morning.name}</span>
      </button>
    </div>
  );
}
