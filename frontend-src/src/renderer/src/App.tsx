import { Component, Suspense, lazy, useEffect, type ErrorInfo, type ReactNode } from "react";
import { RouterProvider, useRouter } from "./router";
import { AuthProvider, useAuth } from "./context/auth-context";
import { ThemeProvider } from "./context/theme-context";
import { LoginPage } from "./pages/LoginPage";
import "./pages/pages.css";

const WorkspaceApp = lazy(() => import("./WorkspaceApp"));
const AdminShell = lazy(() => import("./AdminShell"));

interface ErrorBoundaryState {
  error: Error | null;
}

class AppErrorBoundary extends Component<{ children: ReactNode }, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("App render error:", error, info);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="xp-root">
          <div className="xp-boot" role="alert" style={{ padding: "24px" }}>
            <img src="/ppt-assets/witch-hat.png" alt="" aria-hidden="true" />
            <p style={{ color: "var(--xp-text)", margin: 0 }}>页面加载遇到一点问题</p>
            <p style={{ fontSize: "12.5px", maxWidth: "360px", margin: 0 }}>
              {this.state.error.message || "网络波动或浏览器兼容性异常"}
            </p>
            <button
              type="button"
              className="xp-primary"
              onClick={() => window.location.reload()}
            >
              重新加载
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function WorkspaceBoot({ text = "正在连接心迹…" }: { text?: string }): JSX.Element {
  return (
    <div className="xp-root">
      <div className="xp-boot" role="status">
        <img src="/ppt-assets/witch-hat.png" alt="" aria-hidden="true" />
        <p>{text}</p>
      </div>
    </div>
  );
}

function AppShell(): JSX.Element {
  const { path, replace } = useRouter();
  const auth = useAuth();
  const canAdminister = auth.multiUser && auth.isAdmin;

  useEffect(() => {
    if (auth.loading) return;
    if (path === "/admin" && !canAdminister) {
      replace(auth.multiUser && !auth.authenticated ? "/login" : "/chat");
      return;
    }
    if (auth.multiUser && !auth.authenticated && path !== "/login") {
      replace("/login");
    } else if (auth.authenticated && path === "/login") {
      replace("/chat");
    }
  }, [auth.loading, auth.multiUser, auth.authenticated, canAdminister, path, replace]);

  if (auth.loading) {
    return <WorkspaceBoot />;
  }

  if (auth.multiUser && !auth.authenticated) {
    return (
      <div className="xp-root">
        <LoginPage />
      </div>
    );
  }

  if (path === "/admin") {
    if (!canAdminister) return <WorkspaceBoot />;
    return (
      <Suspense fallback={<WorkspaceBoot text="正在进入管理台…" />}>
        <AdminShell />
      </Suspense>
    );
  }

  return (
    <Suspense fallback={<WorkspaceBoot text="正在唤醒心迹工作区…" />}>
      <WorkspaceApp />
    </Suspense>
  );
}

function App(): JSX.Element {
  return (
    <ThemeProvider>
      <AppErrorBoundary>
        <RouterProvider>
          <AuthProvider>
            <AppShell />
          </AuthProvider>
        </RouterProvider>
      </AppErrorBoundary>
    </ThemeProvider>
  );
}

export default App;
