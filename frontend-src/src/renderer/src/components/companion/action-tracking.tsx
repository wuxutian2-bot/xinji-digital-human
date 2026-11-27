import { useState } from "react";
import { useCompanion } from "./companion-context";
import { actionMethods, dimensions, experienceScenes } from "./types";
import type { ActionItem, ActionPlan } from "./types";
import {
  inReviewWindow,
  reviewWindow,
  scorePair,
} from "./intervention-effects";

function ScoreSelect({
  value,
  onChange,
  label,
}: {
  value: string;
  onChange: (value: string) => void;
  label: string;
}) {
  return (
    <label>
      {label}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">暂不评分</option>
        {Array.from({ length: 11 }, (_, n) => (
          <option key={n} value={n}>
            {n} 分
          </option>
        ))}
      </select>
    </label>
  );
}

export function ActionCheckIn({ action }: { action: ActionItem }) {
  const { busy, mutate } = useCompanion();
  const [score, setScore] = useState("");
  const [plan, setPlan] = useState<ActionPlan>(
    action.plan ?? {
      method: "other",
      scene: "general",
      dimension: "stress",
    },
  );
  const tracking = action.tracking;
  if (!tracking && action.status !== "pending") return null;
  const path = `/actions/${action.id}`;
  if (!tracking)
    return (
      <details className="xj-checkin" open={action.plan ? true : undefined}>
        <summary>开始前，记录这次尝试</summary>
        <form
          onSubmit={async (event) => {
            event.preventDefault();
            if (
              await mutate(path + "/start", "PUT", {
                ...plan,
                score: score === "" ? null : Number(score),
              })
            )
              setScore("");
          }}
        >
          {(
            [
              ["method", "做法", actionMethods],
              ["scene", "场景", { ...experienceScenes, general: "其他场景" }],
              ["dimension", "想观察的感受", dimensions],
            ] as const
          ).map(([key, label, options]) => (
            <label key={key}>
              {label}
              <select
                value={plan[key]}
                onChange={(event) =>
                  setPlan({ ...plan, [key]: event.target.value })
                }
              >
                {Object.entries(options).map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <ScoreSelect
            value={score}
            onChange={setScore}
            label={`现在的${dimensions[plan.dimension]}（0～10 分）`}
          />
          <button type="submit" disabled={busy}>
            记下开始时间
          </button>
        </form>
      </details>
    );

  const timeAt = (minutes: number) =>
    new Date(
      Date.parse(tracking.started_at) + minutes * 60000,
    ).toLocaleTimeString("zh-CN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  return (
    <section className="xj-checkin">
      <p>
        {actionMethods[tracking.method]} ·{" "}
        {tracking.scene === "general"
          ? "其他场景"
          : experienceScenes[tracking.scene]}
      </p>
      <p>{scorePair(tracking)}</p>
      {!tracking.after_id && (
        <>
          <p className="xj-muted">
            这次复评时段为 {timeAt(reviewWindow.min)}～
            {timeAt(reviewWindow.max)}（开始后 {reviewWindow.min}～
            {reviewWindow.max} 分钟）。完成和跳过都可以记录感受。
          </p>
          {action.status !== "pending" && (
            <form
              onSubmit={async (event) => {
                event.preventDefault();
                await mutate(path + "/review", "PUT", { score: Number(score) });
              }}
            >
              <ScoreSelect
                value={score}
                onChange={setScore}
                label={`此刻的${dimensions[tracking.dimension]}（0～10 分）`}
              />
              <button type="submit" disabled={busy || score === ""}>
                保存复评
              </button>
            </form>
          )}
        </>
      )}
      {tracking.after != null && !inReviewWindow(tracking) && (
        <p className="xj-muted">已保留本次评分。推荐只参考约定时段内的复评。</p>
      )}
    </section>
  );
}
