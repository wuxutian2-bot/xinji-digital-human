import { useEffect, useRef, useState } from "react";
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
  const dialog = useRef<HTMLDialogElement>(null);
  const [adult, setAdult] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [allowCloud, setAllowCloud] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (suspended || saved) {
      if (dialog.current?.open) dialog.current.close();
    } else if (dialog.current && !dialog.current.open) {
      dialog.current.showModal();
    }
  }, [saved, suspended]);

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

  return (
    <dialog
      ref={dialog}
      className="xj xj-consent-dialog"
      aria-labelledby="cloud-consent-title"
      aria-describedby="cloud-consent-description"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) void save(false);
      }}
    >
      <section className="xj-consent-card">
        <h2 id="cloud-consent-title">选择是否开启云端兜底</h2>
        <p id="cloud-consent-description">
          开启后，兜底时对话所需的文字会发送给 DeepSeek，待朗读的回复文字会发送给 Edge TTS。
          你可以随时在「我的心迹 → 数据与隐私」更改选择。
        </p>
        <label className="xj-check">
          <input type="checkbox" checked={adult} onChange={(e) => setAdult(e.target.checked)} />
          我已年满 18 周岁
        </label>
        <label className="xj-check">
          <input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
          我已阅读说明并自愿使用心迹
        </label>
        <label className="xj-check">
          <input type="checkbox" checked={allowCloud} onChange={(e) => setAllowCloud(e.target.checked)} />
          {CLOUD_CONSENT_LABEL}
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
    </dialog>
  );
}
