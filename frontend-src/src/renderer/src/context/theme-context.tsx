import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export type AppTheme = "starry" | "morning";

export const THEME_STORAGE_KEY = "xinji-theme";
export const DEFAULT_THEME: AppTheme = "starry";

export const THEME_META: Record<
  AppTheme,
  {
    name: string;
    shortName: string;
    tagline: string;
    greeting: string;
    description: string;
  }
> = {
  starry: {
    name: "通透星夜版",
    shortName: "星夜",
    tagline: "丝绒星空 · 月光玻璃",
    greeting: "今晚的星光很温柔，慢慢说就好",
    description: "深邃丝绒夜紫搭配月光玻璃层与暖琥珀金，适合夜间安静倾诉。",
  },
  morning: {
    name: "暖白晨光版",
    shortName: "晨光",
    tagline: "暖白晨光 · 燕麦手账",
    greeting: "早安，愿你今天松弛一点",
    description: "温润燕麦暖白纸感搭配焦糖陶土橙点缀，适合日间轻松记录与回看。",
  },
};

function readInitialTheme(): AppTheme {
  if (typeof window === "undefined") return DEFAULT_THEME;
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "starry" || stored === "morning") return stored;
  } catch {
    // Ignore storage read errors in restricted contexts.
  }
  const attr = document.documentElement.dataset.theme;
  if (attr === "starry" || attr === "morning") return attr;
  return DEFAULT_THEME;
}

function applyThemeToDocument(theme: AppTheme) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.dataset.theme = theme;
  root.classList.toggle("dark", theme === "starry");
  root.classList.toggle("light", theme === "morning");
  root.style.colorScheme = theme === "morning" ? "light" : "dark";
  root.style.background = theme === "morning" ? "#f5efe8" : "#131024";
}

interface ThemeContextValue {
  theme: AppTheme;
  isStarry: boolean;
  isMorning: boolean;
  setTheme: (next: AppTheme) => void;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: DEFAULT_THEME,
  isStarry: true,
  isMorning: false,
  setTheme: () => {},
  toggleTheme: () => {},
});

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<AppTheme>(readInitialTheme);

  useEffect(() => {
    applyThemeToDocument(theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage write errors in restricted contexts.
    }
  }, [theme]);

  const setTheme = useCallback((next: AppTheme) => {
    setThemeState(next);
  }, []);

  const toggleTheme = useCallback(() => {
    setThemeState((prev) => (prev === "starry" ? "morning" : "starry"));
  }, []);

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme,
      isStarry: theme === "starry",
      isMorning: theme === "morning",
      setTheme,
      toggleTheme,
    }),
    [theme, setTheme, toggleTheme],
  );

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function useAppTheme(): ThemeContextValue {
  return useContext(ThemeContext);
}
