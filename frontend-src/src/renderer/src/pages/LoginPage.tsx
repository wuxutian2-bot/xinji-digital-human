import { useState } from "react";
import { useAuth } from "@/context/auth-context";
import { InteractiveChibi } from "@/components/layout/InteractiveChibi";

type Mode = "login" | "register";

const pillars = [
  {
    icon: "/ppt-assets/crystal-ball.png",
    title: "长期状态建模",
    tag: "跨日趋势追踪",
  },
  {
    icon: "/ppt-assets/shield.png",
    title: "分层安全守护",
    tag: "非医疗情绪陪伴",
  },
  {
    icon: "/ppt-assets/chat-bubbles.png",
    title: "六角色协同仲裁",
    tag: "回应依据可回看",
  },
];

export function LoginPage() {
  const auth = useAuth();
  const [mode, setMode] = useState<Mode>("login");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [localError, setLocalError] = useState("");
  const registering = mode === "register";
  const error = localError || auth.error;

  const switchMode = (next: Mode) => {
    setMode(next);
    setLocalError("");
    auth.clearError();
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setLocalError("");
    if (registering) {
      if (password !== confirm) return setLocalError("两次输入的密码不一致。");
      if (!agreed) return setLocalError("请先勾选知情确认。");
    }
    setBusy(true);
    try {
      if (registering) await auth.register(username, password, displayName);
      else await auth.login(username, password);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="xp-login">
      <div className="xp-login-stage">
        <section className="xp-login-hero" aria-label="心迹">
          <div className="xp-login-brand">
            <img src="/ppt-assets/witch-hat.png" alt="" aria-hidden="true" />
            <strong>心迹 · XINJI</strong>
          </div>
          <h1>
            有人记得你的变化，
            <br />
            也听得懂你此刻的需要。
          </h1>
          <ul className="xp-login-pillars">
            {pillars.map((p) => (
              <li key={p.title}>
                <img src={p.icon} alt="" aria-hidden="true" />
                <div>
                  <strong>{p.title}</strong>
                  <span>{p.tag}</span>
                </div>
              </li>
            ))}
          </ul>
          <div className="xp-login-mascot">
            <InteractiveChibi />
          </div>
        </section>

        <section
          className="xp-login-panel"
          aria-label={registering ? "注册" : "登录"}
        >
          <div className="xp-login-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={!registering}
              onClick={() => switchMode("login")}
            >
              登录
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={registering}
              onClick={() => switchMode("register")}
            >
              注册
            </button>
          </div>
          <form onSubmit={submit} className="xp-form" noValidate>
            <h2>{registering ? "创建账号" : "欢迎回来"}</h2>
            <label>
              邮箱 / 用户名
              <input
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="邮箱或 2–32 位用户名"
                required
              />
            </label>
            {registering && (
              <label>
                昵称（选填）
                <input
                  autoComplete="nickname"
                  value={displayName}
                  maxLength={32}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="希望心迹怎么称呼你"
                />
              </label>
            )}
            <label>
              密码
              <input
                type="password"
                autoComplete={registering ? "new-password" : "current-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="至少 8 位"
                required
              />
            </label>
            {registering && (
              <>
                <label>
                  确认密码
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={confirm}
                    onChange={(e) => setConfirm(e.target.value)}
                    placeholder="再次输入密码"
                    required
                  />
                </label>
                <label className="xp-check">
                  <input
                    type="checkbox"
                    checked={agreed}
                    onChange={(e) => setAgreed(e.target.checked)}
                  />
                  <span>
                    我已成年，了解心迹仅作情绪陪伴、不替代医疗诊断。
                  </span>
                </label>
              </>
            )}
            {error && (
              <p className="xp-error" role="alert">
                {error}
              </p>
            )}
            <button
              className="xp-primary"
              type="submit"
              disabled={busy || !username.trim() || !password}
            >
              {busy ? "请稍候…" : registering ? "注册并进入" : "登录"}
            </button>
          </form>
        </section>
      </div>
    </main>
  );
}
