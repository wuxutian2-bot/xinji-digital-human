import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

const defaultBaseUrl =
  typeof window !== "undefined" && /^https?:$/.test(window.location.protocol)
    ? window.location.origin
    : "http://127.0.0.1:12393";

export interface AuthUser {
  id: string;
  username: string;
  display_name: string;
  created_at: string | null;
  role?: "user" | "admin";
}

export type RegistrationMode = "open" | "invite_only" | "closed";

interface AuthContextValue {
  /** "multi_user" requires login; any other mode is the single local profile. */
  mode: string;
  multiUser: boolean;
  isAdmin: boolean;
  registrationMode: RegistrationMode;
  user: AuthUser | null;
  authenticated: boolean;
  loading: boolean;
  /** Kept in memory only; the browser relies on the HttpOnly session cookie. */
  token: string | null;
  error: string;
  login: (username: string, password: string) => Promise<boolean>;
  register: (
    username: string,
    password: string,
    displayName?: string,
    inviteCode?: string,
  ) => Promise<boolean>;
  logout: () => Promise<void>;
  updateProfile: (displayName: string) => Promise<boolean>;
  changePassword: (current: string, next: string) => Promise<boolean>;
  deleteAccount: (password: string) => Promise<boolean>;
  refreshAuth: () => Promise<void>;
  clearError: () => void;
}

const Context = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const value = useContext(Context);
  if (!value) throw new Error("AuthProvider missing");
  return value;
}

async function request<T>(
  baseUrl: string,
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await fetch(`${baseUrl}/api/auth${path}`, {
    method,
    credentials: "include",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : "操作未完成，请检查输入或服务连接。",
    );
  }
  return data as T;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  // Same-origin by default: the session cookie is bound to the page origin.
  const baseUrl = defaultBaseUrl;
  const [mode, setMode] = useState("local_user");
  const [registrationMode, setRegistrationMode] = useState<RegistrationMode>("open");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authenticated, setAuthenticated] = useState(false);
  const [loading, setLoading] = useState(true);
  const [token, setToken] = useState<string | null>(null);
  const [error, setError] = useState("");
  const alive = useRef(true);
  useEffect(
    () => () => {
      alive.current = false;
    },
    [],
  );

  const refreshAuth = useCallback(async () => {
    try {
      const me = await request<{
        mode: string;
        authenticated: boolean;
        user: AuthUser | null;
        registration_mode?: RegistrationMode;
      }>(baseUrl, "/me");
      if (!alive.current) return;
      setMode(me.mode);
      setRegistrationMode(me.registration_mode ?? "open");
      setAuthenticated(me.authenticated);
      setUser(me.user);
      if (!me.authenticated) setToken(null);
      setError("");
    } catch (e) {
      if (!alive.current) return;
      setError(e instanceof Error ? e.message : "无法连接到心迹服务。");
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [baseUrl]);

  useEffect(() => {
    void refreshAuth();
  }, [refreshAuth]);

  const applySession = (data: { user: AuthUser; token?: string }) => {
    setUser(data.user);
    setAuthenticated(true);
    setToken(data.token ?? null);
    setMode("multi_user");
    setError("");
  };

  const guarded = useCallback(
    async (action: () => Promise<void>): Promise<boolean> => {
      setError("");
      try {
        await action();
        return true;
      } catch (e) {
        setError(e instanceof Error ? e.message : "操作失败，请稍后重试。");
        return false;
      }
    },
    [],
  );

  const login = useCallback(
    (username: string, password: string) =>
      guarded(async () => {
        applySession(
          await request(baseUrl, "/login", "POST", { username, password }),
        );
      }),
    [baseUrl, guarded],
  );

  const register = useCallback(
    (username: string, password: string, displayName?: string, inviteCode?: string) =>
      guarded(async () => {
        applySession(
          await request(baseUrl, "/register", "POST", {
            username,
            password,
            display_name: displayName || null,
            invite_code: inviteCode?.trim() || null,
          }),
        );
      }),
    [baseUrl, guarded],
  );

  const resetSession = useCallback(() => {
    void import("@/services/websocket-service")
      .then((m) => m.wsService.disconnect())
      .catch(() => undefined);
    setUser(null);
    setAuthenticated(false);
    setToken(null);
  }, []);

  const logout = useCallback(async () => {
    try {
      await request(baseUrl, "/logout", "POST");
    } catch {
      /* The local state is cleared either way. */
    }
    resetSession();
  }, [baseUrl, resetSession]);

  const updateProfile = useCallback(
    (displayName: string) =>
      guarded(async () => {
        const data = await request<{ user: AuthUser }>(
          baseUrl,
          "/profile",
          "PATCH",
          { display_name: displayName },
        );
        setUser(data.user);
      }),
    [baseUrl, guarded],
  );

  const changePassword = useCallback(
    (current: string, next: string) =>
      guarded(async () => {
        const data = await request<{ user: AuthUser; token?: string }>(
          baseUrl,
          "/password",
          "PUT",
          { current_password: current, new_password: next },
        );
        setToken(data.token ?? null);
      }),
    [baseUrl, guarded],
  );

  const deleteAccount = useCallback(
    (password: string) =>
      guarded(async () => {
        await request(baseUrl, "/account", "DELETE", { password });
        resetSession();
      }),
    [baseUrl, guarded, resetSession],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      mode,
      multiUser: mode === "multi_user",
      isAdmin: user?.role === "admin",
      registrationMode,
      user,
      authenticated,
      loading,
      token,
      error,
      login,
      register,
      logout,
      updateProfile,
      changePassword,
      deleteAccount,
      refreshAuth,
      clearError: () => setError(""),
    }),
    [
      mode,
      registrationMode,
      user,
      authenticated,
      loading,
      token,
      error,
      login,
      register,
      logout,
      updateProfile,
      changePassword,
      deleteAccount,
      refreshAuth,
    ],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
