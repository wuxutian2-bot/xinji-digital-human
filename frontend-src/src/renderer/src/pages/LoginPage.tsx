import { useState } from "react";
import { useAuth } from "@/context/auth-context";
import { InteractiveChibi } from "@/components/layout/InteractiveChibi";
import { ThemeSwitcher } from "@/components/layout/ThemeSwitcher";
import { PillarEmblem, XinjiLogoMark } from "@/components/layout/XinjiMarks";
import { validateRegistrationEmail } from "@/utils/email-validation";

type Mode = "login" | "register";

const pillars = [
  {
    key: "step" as const,
    title: "记得你的每一步",
    tag: "陪你看见情绪与状态的悄然变化",
  },
  {
    key: "boundary" as const,
    title: "温柔且有边界的陪伴",
    tag: "随时倾听，不评判也不急着说教",
  },
  {
    key: "multi" as const,
    title: "多视角的细腻理解",
    tag: "每次回应都真诚温暖、有迹可循",
  },
];

const stars = [
  { left: "6%", top: "14%", size: 2.5, delay: "0s", dur: "4.2s" },
  { left: "15%", top: "30%", size: 2, delay: "1.1s", dur: "3.6s" },
  { left: "24%", top: "10%", size: 3.2, delay: "0.6s", dur: "4.8s" },
  { left: "36%", top: "22%", size: 2, delay: "2.3s", dur: "3.9s" },
  { left: "48%", top: "8%", size: 2.8, delay: "1.7s", dur: "4.5s" },
  { left: "61%", top: "16%", size: 3, delay: "0.3s", dur: "3.8s" },
  { left: "73%", top: "12%", size: 2.2, delay: "2.6s", dur: "4.6s" },
  { left: "86%", top: "21%", size: 3, delay: "0.9s", dur: "3.7s" },
  { left: "94%", top: "11%", size: 2.4, delay: "1.5s", dur: "4.1s" },
  { left: "9%", top: "62%", size: 2.2, delay: "1.9s", dur: "4.1s" },
  { left: "21%", top: "82%", size: 2.8, delay: "0.4s", dur: "4.7s" },
  { left: "42%", top: "88%", size: 2.2, delay: "2.1s", dur: "3.5s" },
  { left: "59%", top: "79%", size: 2.6, delay: "1.3s", dur: "4.3s" },
  { left: "79%", top: "68%", size: 2.2, delay: "0.7s", dur: "3.9s" },
  { left: "91%", top: "80%", size: 3, delay: "2.4s", dur: "4.4s" },
];

const meteors = [
  { left: "78%", top: "-4%", delay: "0.4s", dur: "4.8s", len: 170 },
  { left: "98%", top: "10%", delay: "2.1s", dur: "5.8s", len: 205 },
  { left: "56%", top: "-6%", delay: "3.6s", dur: "5.2s", len: 150 },
  { left: "90%", top: "28%", delay: "5.2s", dur: "6.2s", len: 185 },
  { left: "34%", top: "-5%", delay: "6.9s", dur: "5.0s", len: 140 },
];

export function LoginPage() {
  const auth = useAuth();
  const [mode, setMode] = useState<Mode>("login");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [localError, setLocalError] = useState("");
  const registrationClosed = auth.registrationMode === "closed";
  const inviteRequired = auth.registrationMode === "invite_only";
  const registering = mode === "register" && !registrationClosed;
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
      const emailError = validateRegistrationEmail(username);
      if (emailError) return setLocalError(emailError);
      if (inviteRequired && !inviteCode.trim()) return setLocalError("请输入邀请码。");
      if (password !== confirm) return setLocalError("两次输入的密码不一致。");
      if (!agreed) return setLocalError("请先勾选知情确认。");
    }
    setBusy(true);
    try {
      if (registering) {
        await auth.register(
          username,
          password,
          displayName,
          inviteRequired ? inviteCode : undefined,
        );
      } else {
        await auth.login(username, password);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="xp-login">
      <div className="xp-login-backdrop" aria-hidden="true">
        <div className="xp-sky-nebula" />
        <svg
          className="xp-login-orbits"
          viewBox="0 0 1440 900"
          preserveAspectRatio="xMidYMid slice"
        >
          <path
            d="M -140 240 Q 480 20 1580 390"
            fill="none"
            stroke="currentColor"
            strokeWidth="1"
            opacity="0.16"
          />
          <path
            d="M -100 770 Q 620 460 1560 850"
            fill="none"
            stroke="currentColor"
            strokeWidth="1"
            opacity="0.11"
          />
          {/* Subtle constellation links on upper-left & lower-right sky */}
          <polyline
            points="92,130 218,194 345,102 470,170"
            fill="none"
            stroke="currentColor"
            strokeWidth="0.8"
            strokeDasharray="3 5"
            opacity="0.14"
          />
          <polyline
            points="1060,650 1190,590 1315,695"
            fill="none"
            stroke="currentColor"
            strokeWidth="0.8"
            strokeDasharray="3 5"
            opacity="0.14"
          />
        </svg>

        <div className="xp-sky-stars">
          {stars.map((s, i) => (
            <span
              key={i}
              className="xp-sky-star"
              style={{
                left: s.left,
                top: s.top,
                width: `${s.size}px`,
                height: `${s.size}px`,
                animationDelay: s.delay,
                animationDuration: s.dur,
              }}
            />
          ))}
        </div>

        <div className="xp-sky-meteors">
          {meteors.map((m, i) => (
            <span
              key={i}
              className="xp-sky-meteor"
              style={{
                left: m.left,
                top: m.top,
                width: `${m.len}px`,
                animationDelay: m.delay,
                animationDuration: m.dur,
              }}
            />
          ))}
        </div>
      </div>

      <div className="xp-login-shell">
        <header className="xp-login-topbar">
          <div className="xp-login-brand">
            <XinjiLogoMark size={44} />
            <div className="xp-login-brand-text">
              <strong>心迹</strong>
              <span>XINJI</span>
            </div>
          </div>

          <div className="xp-login-switcher">
            <ThemeSwitcher variant="pill" />
          </div>
        </header>

        <div className="xp-login-canvas">
          <div className="xp-login-stage">
            <section className="xp-login-hero" aria-label="心迹">
              <h1>
                有人记得你的变化，
                <br />
                也听得懂你此刻的需要。
              </h1>

              <ul className="xp-login-pillars">
                {pillars.map(({ key, title, tag }) => (
                  <li key={key} className={`xp-pillar-card is-${key}`}>
                    <div className="xp-pillar-emblem">
                      <PillarEmblem variant={key} />
                    </div>
                    <strong>{title}</strong>
                    <span>{tag}</span>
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
              <div className="xp-login-card">
                <div className="xp-login-tabs" role="tablist">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={!registering}
                    onClick={() => switchMode("login")}
                  >
                    登录
                  </button>
                  {!registrationClosed && (
                    <button
                      type="button"
                      role="tab"
                      aria-selected={registering}
                      onClick={() => switchMode("register")}
                    >
                      注册
                    </button>
                  )}
                </div>

                <form onSubmit={submit} className="xp-form" noValidate>
                  <h2>{registering ? "开启你的心迹" : "欢迎回来"}</h2>

                  {registrationClosed && (
                    <p className="xp-muted xp-login-registration-note">
                      当前暂停公开注册，请联系管理员开通账号
                    </p>
                  )}

                  <label>
                    邮箱
                    <input
                      type={registering ? "email" : "text"}
                      inputMode="email"
                      autoComplete={registering ? "email" : "username"}
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      placeholder={
                        registering
                          ? "请输入常见邮箱（如 @qq.com、@163.com、@gmail.com）"
                          : "请输入注册邮箱"
                      }
                      required
                    />
                  </label>

                  {registering && (
                    <label>
                      用户名 / 昵称（选填）
                      <input
                        autoComplete="nickname"
                        value={displayName}
                        maxLength={32}
                        onChange={(e) => setDisplayName(e.target.value)}
                        placeholder="希望心迹怎么称呼你"
                      />
                    </label>
                  )}

                  {registering && inviteRequired && (
                    <label>
                      邀请码
                      <input
                        value={inviteCode}
                        maxLength={64}
                        onChange={(e) => setInviteCode(e.target.value)}
                        placeholder="请输入邀请码"
                        autoComplete="off"
                        required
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
                      placeholder="至少 8 位字符"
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
                    className="xp-primary xp-login-submit"
                    type="submit"
                    disabled={
                      busy ||
                      !username.trim() ||
                      !password ||
                      (registering && inviteRequired && !inviteCode.trim())
                    }
                  >
                    {busy ? "请稍候…" : registering ? "创建我的空间" : "进入心迹"}
                  </button>
                </form>
              </div>
            </section>
          </div>
        </div>
      </div>
    </main>
  );
}
