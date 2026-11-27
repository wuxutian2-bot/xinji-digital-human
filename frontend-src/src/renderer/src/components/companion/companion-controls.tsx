import { ResponseReason } from "./arbitration-details";
import { matchingExperience } from "./personal-experiences";
import { useRef, useState } from "react";
import { useAiState } from "@/context/ai-state-context";
import { useCompanion } from "./companion-context";
import { recommendStep, evidenceText } from "./intervention-effects";
import type { ActionPlan, Feedback, Mode } from "./types";

export function CompanionEntry() {
  const c = useCompanion();
  const [dismissed, setDismissed] = useState(false);
  const openedAt = useRef(Date.now());
  const pending = c.actions.find((a) => a.status === "pending");
  const revisit = pending && Date.parse(pending.created_at) < openedAt.current;
  return (
    <div className="xj xj-entry">
      <button
        className="xj-entry-main"
        aria-label="打开我的心迹"
        onClick={() => c.show()}
      >
        <span className="xj-entry-icon" aria-hidden="true">
          <img src="/ppt-assets/bunny-book.png" alt="" />
        </span>
        <span className="xj-entry-copy">
          <span className="xj-entry-badge">01 | 长期状态与多智能体回放</span>
          <strong>我的心迹</strong>
          <small>记下感受 · 看跨日变化 · 留下有用的做法</small>
        </span>
        <img
          className="xj-entry-mascot"
          src="/ppt-assets/chibi-study.png"
          alt=""
          aria-hidden="true"
        />
        <span className="xj-entry-arrow" aria-hidden="true">
          ›
        </span>
      </button>
      {c.profile?.trial_mode && !c.profile.consent?.accepted && (
        <button className="xj-reminder" onClick={() => c.show("trial")}>
          开始前，先了解本次体验
        </button>
      )}
      {revisit && !dismissed && (
        <div className="xj-reminder">
          <button
            onClick={() => {
              c.show("actions");
              setDismissed(true);
            }}
          >
            上次的小步骤，想回顾一下吗？
          </button>
          <button aria-label="稍后回顾" onClick={() => setDismissed(true)}>
            ×
          </button>
        </div>
      )}
    </div>
  );
}

export function SupportChoices() {
  const { mode, selectMode, connected, profile } = useCompanion();
  const { aiState } = useAiState();
  const disabled =
    !connected ||
    !profile ||
    aiState === "thinking-speaking" ||
    aiState === "listening" ||
    (profile?.trial_mode && !profile.consent?.accepted);
  return (
    <div className="xj xj-support" aria-label="你希望我怎么陪你">
      <span className="xj-support-label">
        <img src="/ppt-assets/chat-bubbles.png" alt="" aria-hidden="true" />
        你希望我怎么陪你
      </span>
      {(
        [
          ["listen", "先听我说", "/ppt-assets/chibi-wink.png"],
          ["clarify", "帮我梳理", "/ppt-assets/chibi-book.png"],
          ["solve", "一起想办法", "/ppt-assets/chibi-checklist.png"],
        ] as [Mode, string, string][]
      ).map(([key, label, icon]) => (
        <button
          key={key}
          disabled={Boolean(disabled)}
          aria-pressed={mode === key}
          onClick={() => selectMode(mode === key ? null : key)}
        >
          <img src={icon} alt="" aria-hidden="true" />
          <span>{label}</span>
        </button>
      ))}
    </div>
  );
}

export function ReplyControls({
  turnId,
  answer,
  latestQuestion,
}: {
  turnId?: string;
  answer: string;
  latestQuestion?: string;
}) {
  const c = useCompanion();
  const turn = c.turns.find((t) => t.id === turnId);
  const [text, setText] = useState("");
  const [plan, setPlan] = useState<ActionPlan>();
  const [dismissedTurn, setDismissedTurn] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  if (!turn || !turnId)
    return (
      <div
        className="xj xj-reply-controls"
        onClick={(e) => e.stopPropagation()}
      >
        <ResponseReason />
      </div>
    );
  const canSuggest =
    latestQuestion &&
    turnId !== dismissedTurn &&
    c.profile &&
    !c.crisis &&
    (!c.profile.trial_mode || c.profile.consent?.accepted) &&
    c.mode !== "listen" &&
    c.mode !== "clarify";
  const recommendation = canSuggest
    ? recommendStep(c.actions, latestQuestion!, turn)
    : undefined;
  const experience =
    canSuggest && !recommendation
      ? matchingExperience(c.experiences, latestQuestion!, turn)
      : undefined;
  const hasPending =
    (experience || recommendation) &&
    c.actions.some((action) => action.status === "pending");
  return (
    <div className="xj xj-reply-controls" onClick={(e) => e.stopPropagation()}>
      <ResponseReason turn={turn} />
      {(["helpful", "unhelpful"] as Feedback[]).map((value) => (
        <button
          key={value}
          disabled={c.busy}
          aria-pressed={turn.feedback === value}
          onClick={() =>
            void c.mutate(`/turns/${turnId}/feedback`, "PUT", {
              value: turn.feedback === value ? "unspecified" : value,
            })
          }
        >
          {value === "helpful" ? "有帮助" : "没帮助"}
        </button>
      ))}
      {turn.final_strategy === "collaborative_problem_solving" && (
        <button
          onClick={() => {
            setPlan(undefined);
            setText("");
            dialog.current?.showModal();
          }}
        >
          保存一个小步骤
        </button>
      )}
      {recommendation && (
        <div className="xj-experience-recall">
          <strong>这次想试试这个做法吗？</strong>
          <p>{recommendation.text}</p>
          <p className="xj-muted">{evidenceText(recommendation)}</p>
          <div className="xj-row">
            {hasPending ? (
              <button onClick={() => c.show("actions")}>回顾当前小步骤</button>
            ) : (
              <button
                onClick={() => {
                  setText(recommendation.text);
                  setPlan(recommendation.plan);
                  dialog.current?.showModal();
                }}
              >
                用这个做法拟个小步骤
              </button>
            )}
            <button onClick={() => setDismissedTurn(turnId)}>这次不用</button>
          </div>
        </div>
      )}
      {experience && (
        <div className="xj-experience-recall">
          <strong>上次你记下的做法，这次还想试试吗？</strong>
          <p>{experience.text}</p>
          <div className="xj-row">
            {hasPending ? (
              <button onClick={() => c.show("actions")}>
                回顾当前待尝试的小步骤
              </button>
            ) : (
              <button
                onClick={() => {
                  setPlan(undefined);
                  setText(experience.text);
                  dialog.current?.showModal();
                }}
              >
                用这条经验拟个小步骤
              </button>
            )}
            <button onClick={() => setDismissedTurn(turnId)}>这次不用</button>
          </div>
        </div>
      )}
      <dialog
        className="xj xj-action-dialog"
        ref={dialog}
        aria-labelledby={`action-${turnId}`}
      >
        <h2 id={`action-${turnId}`}>只选你愿意尝试的一小步</h2>
        <p className="xj-muted">
          写下一条适合你的普通生活或学习行动。确认后才会保存。
        </p>
        <details>
          <summary>回看这次回答</summary>
          <p>{answer}</p>
        </details>
        <label>
          我愿意尝试
          <textarea
            autoFocus
            value={text}
            maxLength={300}
            onChange={(e) => setText(e.target.value)}
            placeholder="例如：把明天的复习内容分成两项"
          />
        </label>
        {c.error && (
          <p role="alert" className="xj-danger">
            {c.error}
          </p>
        )}
        <div className="xj-row">
          <button
            className="xj-primary"
            disabled={c.busy || !text.trim()}
            onClick={async () => {
              if (
                await c.mutate("/actions", "POST", {
                  text: text.trim(),
                  turn_id: turnId,
                  plan,
                })
              ) {
                dialog.current?.close();
                c.show("actions");
              }
            }}
          >
            确认保存
          </button>
          <button onClick={() => dialog.current?.close()}>暂时不用</button>
        </div>
      </dialog>
    </div>
  );
}
