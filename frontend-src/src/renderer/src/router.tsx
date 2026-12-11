import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

/** Lightweight History-API router (no extra dependency). */
export const ROUTES = [
  "/login",
  "/chat",
  "/insights",
  "/journey",
  "/replay",
  "/settings",
  "/admin",
] as const;
export type RoutePath = (typeof ROUTES)[number];

const useHash = () =>
  typeof window !== "undefined" && window.location.protocol === "file:";

function normalize(raw: string): RoutePath {
  const clean = (raw.split("?")[0].replace(/\/+$/, "") || "/") as string;
  if ((ROUTES as readonly string[]).includes(clean)) return clean as RoutePath;
  return "/chat";
}

function currentPath(): RoutePath {
  if (typeof window === "undefined") return "/chat";
  const search = new URLSearchParams(window.location.search);
  if (search.get("view") === "demo") return "/replay";
  if (useHash()) return normalize(window.location.hash.replace(/^#/, "") || "/");
  return normalize(window.location.pathname);
}

interface RouterValue {
  path: RoutePath;
  navigate: (to: RoutePath) => void;
  replace: (to: RoutePath) => void;
}

const RouterContext = createContext<RouterValue | null>(null);

export function RouterProvider({ children }: { children: React.ReactNode }) {
  const [path, setPath] = useState<RoutePath>(currentPath);

  useEffect(() => {
    const sync = () => setPath(currentPath());
    window.addEventListener("popstate", sync);
    window.addEventListener("hashchange", sync);
    return () => {
      window.removeEventListener("popstate", sync);
      window.removeEventListener("hashchange", sync);
    };
  }, []);

  const go = useCallback((to: RoutePath, mode: "push" | "replace") => {
    if (useHash()) {
      window.location.hash = to;
    } else if (window.location.pathname !== to || window.location.search) {
      window.history[mode === "push" ? "pushState" : "replaceState"](
        null,
        "",
        to,
      );
    }
    setPath(to);
    window.scrollTo?.(0, 0);
  }, []);

  const value = useMemo<RouterValue>(
    () => ({
      path,
      navigate: (to) => go(to, "push"),
      replace: (to) => go(to, "replace"),
    }),
    [path, go],
  );
  return (
    <RouterContext.Provider value={value}>{children}</RouterContext.Provider>
  );
}

export function useRouter(): RouterValue {
  const value = useContext(RouterContext);
  if (!value) throw new Error("RouterProvider missing");
  return value;
}
