import { useEffect, useState } from "react";
import { useAuth } from "@/context/auth-context";
import { useCompanion } from "@/components/companion/companion-context";
import { CLOUD_CONSENT_LABEL } from "@/components/companion/cloud-consent";
import { useWebSocket } from "@/context/websocket-context";
import { useRouter } from "@/router";
import { ThemeSwitcher } from "@/components/layout/ThemeSwitcher";
import { PageShell } from "./page-shell";

function AppearanceCard() {
  return (
    <section className="xp-glass xp-card">
      <div className="xp-card-head">
        <h2>界面配色</h2>
      </div>
      <ThemeSwitcher variant="cards" />
    </section>
  );
}

function AccountCard() {
  const auth = useAuth();
  const [name, setName] = useState(auth.user?.display_name ?? "");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [showPwd, setShowPwd] = useState(false);
  const [notice, setNotice] = useState("");

  if (!auth.multiUser) {
    return (
      <section className="xp-glass xp-card">
        <h2>本机档案</h2>
        <p className="xp-muted">数据仅保存在本机。</p>
      </section>
    );
  }

  return (
    <section className="xp-glass xp-card">
      <div className="xp-card-head">
        <h2>账号与安全</h2>
      </div>
      {auth.error && (
        <p className="xp-error" role="alert">
          {auth.error}
        </p>
      )}
      {notice && (
        <p className="xp-success" role="status">
          {notice}
        </p>
      )}
      <form
        className="xp-form xp-inline-form"
        onSubmit={async (e) => {
          e.preventDefault();
          setNotice("");
          if (await auth.updateProfile(name)) setNotice("昵称已保存");
        }}
      >
        <label>
          昵称
          <input
            value={name}
            maxLength={32}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <button className="xp-primary" type="submit" disabled={!name.trim()}>
          保存
        </button>
      </form>

      <div className="xp-divider" />
      <button
        type="button"
        className="xp-ghost-link"
        aria-expanded={showPwd}
        onClick={() => setShowPwd((v) => !v)}
      >
        {showPwd ? "收起密码修改 ▴" : "修改密码 ▾"}
      </button>
      {showPwd && (
        <form
          className="xp-form xp-pwd-box"
          onSubmit={async (e) => {
            e.preventDefault();
            setNotice("");
            if (await auth.changePassword(current, next)) {
              setCurrent("");
              setNext("");
              setShowPwd(false);
              setNotice("密码已更新");
            }
          }}
        >
          <label>
            当前密码
            <input
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </label>
          <label>
            新密码
            <input
              type="password"
              autoComplete="new-password"
              value={next}
              placeholder="至少 8 位"
              onChange={(e) => setNext(e.target.value)}
            />
          </label>
          <button
            className="xp-secondary"
            type="submit"
            disabled={!current || next.length < 8}
          >
            确认修改
          </button>
        </form>
      )}
    </section>
  );
}

function VoiceCard() {
  const c = useCompanion();
  const { navigate } = useRouter();
  const pref = c.voice?.preference;
  const label = !c.voice?.available
    ? "默认声音"
    : !pref || pref.mode === "default"
      ? "默认声音"
      : pref.mode === "preset"
        ? "预设音色"
        : "自定义音色";
  return (
    <section className="xp-glass xp-card">
      <div className="xp-card-head">
        <h2>声音与数字人</h2>
        <span className="xp-badge-soft">{label}</span>
      </div>
      <div className="xp-row">
        <button
          type="button"
          className="xp-primary"
          disabled={!c.profile}
          onClick={c.showVoice}
        >
          声音设置
        </button>
        <button
          type="button"
          className="xp-secondary"
          onClick={() => {
            navigate("/chat");
            window.setTimeout(
              () => window.dispatchEvent(new Event("xinji:open-settings")),
              80,
            );
          }}
        >
          形象与系统设置
        </button>
      </div>
    </section>
  );
}

function PrivacyDataCard() {
  const c = useCompanion();
  const [accepted, setAccepted] = useState(c.profile?.consent?.accepted ?? false);
  const [adultConfirmed, setAdultConfirmed] = useState(
    c.profile?.consent?.adult_confirmed ?? false,
  );
  const [retain, setRetain] = useState(
    c.profile?.consent?.retain_conversation ?? false,
  );
  const [allowCloud, setAllowCloud] = useState(
    c.profile?.consent?.allow_cloud_processing ?? false,
  );
  const [notice, setNotice] = useState("");

  useEffect(() => {
    setAccepted(c.profile?.consent?.accepted ?? false);
    setAdultConfirmed(c.profile?.consent?.adult_confirmed ?? false);
    setRetain(c.profile?.consent?.retain_conversation ?? false);
    setAllowCloud(c.profile?.consent?.allow_cloud_processing ?? false);
  }, [c.profile?.consent]);

  return (
    <section className="xp-glass xp-card">
      <div className="xp-card-head">
        <h2>数据与隐私</h2>
      </div>
      <div className="xp-setting-row">
        <span>导出全部个人记录（JSON）</span>
        <button
          type="button"
          className="xp-primary"
          disabled={c.busy || !c.profile}
          onClick={async () => {
            setNotice("");
            if (await c.exportData()) setNotice("已开始下载");
          }}
        >
          {c.busy ? "准备中…" : "导出数据"}
        </button>
      </div>
      {notice && (
        <p className="xp-success" role="status">
          {notice}
        </p>
      )}
      {c.profile && (
        <>
          <div className="xp-divider" />
          <div className="xp-form">
            <label className="xp-check">
              <input
                type="checkbox"
                checked={adultConfirmed}
                onChange={(e) => setAdultConfirmed(e.target.checked)}
              />
              <span>我已成年（年满 18 周岁）</span>
            </label>
            <label className="xp-check">
              <input
                type="checkbox"
                checked={accepted}
                onChange={(e) => setAccepted(e.target.checked)}
              />
              <span>我已阅读体验说明，自愿参加本次体验</span>
            </label>
            <label className="xp-check">
              <input
                type="checkbox"
                checked={retain}
                onChange={(e) => setRetain(e.target.checked)}
              />
              <span>保留聊天文本用于项目复核（可选）</span>
            </label>
            <label className="xp-check">
              <input
                type="checkbox"
                checked={allowCloud}
                onChange={(e) => setAllowCloud(e.target.checked)}
              />
              <span>{CLOUD_CONSENT_LABEL}</span>
            </label>
            <p className="xp-muted" style={{ margin: 0 }}>
              确认成年、同意使用并开启云端兜底后，兜底时对话所需的文字会发送给 DeepSeek，待朗读的回复文字会发送给 Edge TTS。保存后从下一轮对话起生效。
            </p>
            <button
              type="button"
              className="xp-secondary"
              disabled={c.busy}
              onClick={async () => {
                setNotice("");
                const canUse = accepted && adultConfirmed;
                if (
                  await c.mutate("/consent", "PUT", {
                    accepted,
                    adult_confirmed: adultConfirmed,
                    retain_conversation: canUse && retain,
                    allow_cloud_processing: canUse && allowCloud,
                  })
                ) {
                  setNotice("隐私设置已保存");
                }
              }}
            >
              保存隐私设置
            </button>
          </div>
        </>
      )}
      <div className="xp-divider" />
      <p className="xp-muted" style={{ margin: 0 }}>
        心迹为情绪陪伴工具，不做医疗诊断；如遇紧迫安全风险，请联系当地急救服务。
      </p>
    </section>
  );
}

function DangerCard() {
  const auth = useAuth();
  const c = useCompanion();
  const { sendMessage, baseUrl } = useWebSocket();
  const [password, setPassword] = useState("");
  const [armed, setArmed] = useState(false);

  const clearProfile = async () => {
    if (
      !window.confirm(
        "将永久删除你全部的感受记录、小步骤、经验和聊天记录，且无法恢复。确定继续吗？",
      )
    )
      return;
    try {
      const response = await fetch(`${baseUrl}/api/companion/profile`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => null);
        throw new Error(detail?.detail || "清空失败，请稍后再试。");
      }
      sendMessage({ type: "create-new-history" });
      await c.refresh();
      window.alert("已清空你的心迹档案。");
    } catch (e) {
      window.alert(e instanceof Error ? e.message : "清空失败，请稍后再试。");
    }
  };

  return (
    <section className="xp-glass xp-card xp-danger">
      <h2>危险操作</h2>
      <div className="xp-danger-row">
        <strong>清空心迹档案</strong>
        <button type="button" className="xp-danger-button" onClick={clearProfile}>
          清空档案
        </button>
      </div>
      {auth.multiUser && (
        <div className="xp-danger-row">
          <div>
            <strong>注销账号</strong>
            {armed && (
              <label className="xp-form" style={{ marginTop: "8px" }}>
                <input
                  type="password"
                  autoComplete="current-password"
                  placeholder="输入密码确认"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </label>
            )}
          </div>
          {armed ? (
            <div className="xp-row">
              <button
                type="button"
                className="xp-danger-button"
                disabled={!password}
                onClick={async () => {
                  if (window.confirm("注销后无法恢复，确定注销账号吗？"))
                    await auth.deleteAccount(password);
                }}
              >
                确认注销
              </button>
              <button
                type="button"
                className="xp-secondary"
                onClick={() => {
                  setArmed(false);
                  setPassword("");
                }}
              >
                取消
              </button>
            </div>
          ) : (
            <button
              type="button"
              className="xp-danger-button"
              onClick={() => setArmed(true)}
            >
              注销账号
            </button>
          )}
        </div>
      )}
    </section>
  );
}

export function SettingsPage() {
  const auth = useAuth();
  const displayName = auth.user?.display_name || "本机用户";

  return (
    <PageShell
      art="/ui-art/settings-banner.jpg"
      title={`我的心迹 · ${displayName}`}
      pills={
        auth.multiUser && auth.user?.username
          ? [{ label: "账号", value: auth.user.username, accent: "cyan" }]
          : undefined
      }
      actions={
        auth.multiUser ? (
          <button
            type="button"
            className="xp-secondary"
            onClick={() => void auth.logout()}
          >
            退出登录
          </button>
        ) : undefined
      }
    >
      <div className="xp-settings-grid">
        <div className="xp-settings-col">
          <AppearanceCard />
          <AccountCard />
          <VoiceCard />
        </div>
        <div className="xp-settings-col">
          <PrivacyDataCard />
          <DangerCard />
        </div>
      </div>
    </PageShell>
  );
}
