import { useState } from "react";
import { useAuth } from "@/context/auth-context";
import { useCompanion } from "@/components/companion/companion-context";
import { useRouter } from "@/router";

/** Slim sidebar summary that replaces the old heavy entry card. */
export function InsightGlance() {
  const auth = useAuth();
  const c = useCompanion();
  const { navigate } = useRouter();
  const [dismissed, setDismissed] = useState(false);
  const pending = c.actions.find((a) => a.status === "pending");
  const name = auth.user?.display_name || c.profile?.label || "你";
  const needsConsent = c.profile?.trial_mode && !c.profile.consent?.accepted;

  return (
    <div className="xp-glance" aria-label="心迹速览">
      <div className="xp-glance-top">
        <span className="xp-glance-avatar" aria-hidden="true">
          {name.slice(0, 1)}
        </span>
        <div>
          <strong>你好，{name}</strong>
          {c.records.length > 0 && <small>{c.records.length} 条记录</small>}
        </div>
      </div>
      <div className="xp-glance-actions">
        <button type="button" onClick={() => c.show("overview")}>
          记一记
        </button>
        <button type="button" onClick={() => c.show("trend")}>
          看变化
        </button>
        <button type="button" onClick={() => navigate("/journey")}>
          小步骤{pending ? ` · ${pending ? 1 : 0}` : ""}
        </button>
      </div>
      {needsConsent && (
        <button
          type="button"
          className="xp-glance-note"
          onClick={() => c.show("trial")}
        >
          查看体验知情说明 ›
        </button>
      )}
      {pending && !dismissed && (
        <div className="xp-glance-note">
          <button type="button" onClick={() => navigate("/journey")}>
            上次的小步骤，想回顾一下吗？
          </button>
          <button
            type="button"
            aria-label="稍后回顾"
            onClick={() => setDismissed(true)}
          >
            ×
          </button>
        </div>
      )}
    </div>
  );
}
