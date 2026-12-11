import { useEffect, useState } from "react";
import { useAuth } from "@/context/auth-context";
import { useCompanion } from "./companion-context";

export const CLOUD_CONSENT_LABEL =
  "允许本地推理离线、超时或繁忙时使用云端兜底（DeepSeek 对话和 Edge TTS 语音，可选）";

export function CloudConsentOnboarding() {
  const { user } = useAuth();
  const { profile, crisis } = useCompanion();

  if (
    !user ||
    profile?.user_id !== user.id ||
    !profile.cloud_fallback_available ||
    profile.synthetic_demo ||
    profile.consent !== null
  ) return null;

  return <CloudConsentDialog key={user.id} suspended={!!crisis} />;
}

function CloudConsentDialog({ suspended }: { suspended: boolean }) {
  const { busy, mutate } = useCompanion();
  const [adult, setAdult] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [allowCloud, setAllowCloud] = useState(false);
  const [saved, setSaved] = useState(false);

  async function save(enable: boolean) {
    if (enable && !(adult && accepted && allowCloud)) return;
    const persisted = await mutate("/consent", "PUT", {
      accepted,
      adult_confirmed: adult,
      retain_conversation: false,
      allow_cloud_processing: enable,
    });
    if (persisted || !enable) {
      setSaved(true);
    }
  }

  useEffect(() => {
    if (suspended || saved) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) {
        event.preventDefault();
        void save(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [suspended, saved, busy, adult, accepted, allowCloud]);

  if (suspended || saved) return null;

  return (
    <div
      className="xj xj-consent-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="cloud-consent-title"
      aria-describedby="cloud-consent-description"
    >
      <section className="xj-consent-dialog xj-consent-card">
        <h2 id="cloud-consent-title">选择是否开启云端兜底</h2>
        <p id="cloud-consent-description">
          开启后，兜底时对话所需的文字会发送给 DeepSeek，待朗读的回复文字会发送给 Edge TTS。
          你可以随时在「我的心迹 → 数据与隐私」更改选择。
        </p>
        <label className="xj-check xj-consent-option" data-checked={adult}>
          <input
            type="checkbox"
            checked={adult}
            onChange={(e) => setAdult(e.target.checked)}
          />
          <span>我已年满 18 周岁</span>
        </label>
        <label className="xj-check xj-consent-option" data-checked={accepted}>
          <input
            type="checkbox"
            checked={accepted}
            onChange={(e) => setAccepted(e.target.checked)}
          />
          <span>我已阅读说明并自愿使用心迹</span>
        </label>
        <label className="xj-check xj-consent-option" data-checked={allowCloud}>
          <input
            type="checkbox"
            checked={allowCloud}
            onChange={(e) => setAllowCloud(e.target.checked)}
          />
          <span>{CLOUD_CONSENT_LABEL}</span>
        </label>
        <div className="xj-consent-actions">
          <button type="button" disabled={busy} onClick={() => void save(false)}>
            暂不开启
          </button>
          <button
            type="button"
            className="xj-primary"
            disabled={busy || !(adult && accepted && allowCloud)}
            onClick={() => void save(true)}
          >
            保存并开启
          </button>
        </div>
      </section>
    </div>
  );
}
