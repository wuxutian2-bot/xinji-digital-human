import { useMemo, useState } from "react";
import { useCompanion } from "@/components/companion/companion-context";
import { Replay } from "@/components/companion/companion-panel";
import { strategyLabels } from "@/components/companion/types";
import type { AgentRole } from "@/components/companion/types";
import { useRouter } from "@/router";
import { PageShell } from "./page-shell";

const roles: { key: AgentRole; name: string }[] = [
  { key: "safety", name: "安全护栏" },
  { key: "state", name: "状态建模" },
  { key: "intent", name: "意图理解" },
  { key: "feedback", name: "反馈调节" },
  { key: "history", name: "跨日记忆" },
  { key: "actor", name: "表达生成" },
];

export function ReplayPage() {
  const c = useCompanion();
  const { navigate } = useRouter();
  const [tools, setTools] = useState(false);
  const needsConsent = c.profile?.trial_mode && !c.profile.consent?.accepted;
  const latestTurn = c.turns[0];
  const winner = latestTurn?.trace.coordination?.winner_role;

  const stats = useMemo(() => {
    const counts: Record<string, number> = {};
    c.turns.forEach((t) => {
      counts[t.final_strategy] = (counts[t.final_strategy] || 0) + 1;
    });
    const top = Object.entries(counts).sort((a, b) => b[1] - a[1])[0];
    return {
      total: c.turns.length,
      top: top ? strategyLabels[top[0]] || top[0] : "—",
      safety: c.turns.filter(
        (t) =>
          t.trace.output_safety_override ||
          t.trace.output_policy_override ||
          t.trace.source === "safety_gate",
      ).length,
      helpful: c.turns.filter((t) => t.feedback === "helpful").length,
    };
  }, [c.turns]);

  return (
    <PageShell
      art="/ui-art/replay-banner.jpg"
      title="多智能体仲裁"
      pills={[
        { label: "回应", value: `${stats.total} 轮`, accent: "cyan" },
        { label: "主导", value: stats.top, accent: "violet" },
        { label: "安全门", value: `${stats.safety} 次`, accent: "amber" },
        { label: "有帮助", value: `${stats.helpful} 次` },
      ]}
    >
      <section className="xp-constellation" aria-label="六角色协同">
        {roles.map((r) => (
          <div
            key={r.key}
            className={`xp-node${winner === r.key ? " is-winner" : ""}`}
          >
            <span className="xp-node-dot" aria-hidden="true" />
            <strong>{r.name}</strong>
          </div>
        ))}
      </section>

      {c.error && (
        <div className="xp-alert" role="alert">
          {c.error}
          <button type="button" onClick={() => void c.refresh()}>
            重试
          </button>
        </div>
      )}

      <div className="xj xp-dark-xj">
        {c.turns.length ? (
          c.turns.map((t) => <Replay key={t.id} turn={t} />)
        ) : (
          <div className="xp-empty-hero">
            <img src="/ppt-assets/crystal-ball.png" alt="" aria-hidden="true" />
            <h3>暂无仲裁记录</h3>
            <button
              type="button"
              className="xp-primary"
              onClick={() => navigate("/chat")}
            >
              前往对话
            </button>
          </div>
        )}
        {c.profile?.trial_mode && (
          <details
            className="xj-card"
            open={tools}
            onToggle={(e) => setTools((e.target as HTMLDetailsElement).open)}
          >
            <summary>组织者工具</summary>
            <div className="xj-row">
              <button
                type="button"
                disabled={c.busy || !!needsConsent}
                onClick={() => void c.mutate("/events", "POST", { name: "visit" })}
              >
                记录到访
              </button>
              <button
                type="button"
                disabled={c.busy || !!needsConsent}
                onClick={() =>
                  void c.mutate("/events", "POST", { name: "return_visit" })
                }
              >
                记录回访
              </button>
            </div>
          </details>
        )}
      </div>
    </PageShell>
  );
}
