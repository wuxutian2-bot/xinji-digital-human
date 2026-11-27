import { useState } from "react";
import { useCompanion } from "./companion-context";
import { experienceScenes } from "./types";
import type { ExperienceScene, PersonalExperience, Turn } from "./types";

import { eligibleReply, sceneWords } from "./intervention-effects";

export function matchingExperience(
  experiences: PersonalExperience[],
  question: string,
  turn: Turn,
) {
  if (!eligibleReply(question, turn)) return undefined;
  // The list is newest edit first. Only recall a note that predates this exchange.
  return experiences.find(
    (item) =>
      item.scene !== "general" &&
      sceneWords[item.scene].test(question) &&
      Date.parse(item.updated_at) < Date.parse(turn.timestamp),
  );
}

function ExperienceEditor({
  actionId,
  experience,
  onClose,
}: {
  actionId: string;
  experience?: PersonalExperience;
  onClose: () => void;
}) {
  const { busy, mutate } = useCompanion();
  const [text, setText] = useState(experience?.text ?? "");
  const [scene, setScene] = useState<ExperienceScene>(
    experience?.scene ?? "general",
  );
  return (
    <form
      className="xj-experience-editor"
      onSubmit={async (event) => {
        event.preventDefault();
        if (
          text.trim() &&
          (await mutate(`/experiences/${actionId}`, "PUT", {
            text: text.trim(),
            scene,
          }))
        )
          onClose();
      }}
    >
      <label>
        哪个做法帮到了我？
        <textarea
          autoFocus
          maxLength={300}
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="比如，先写下最想说的一句话，再练习开口。"
        />
      </label>
      <label>
        想在什么时候再用？
        <select
          value={scene}
          onChange={(event) => setScene(event.target.value as ExperienceScene)}
        >
          <option value="general">仅在我的经验中查看</option>
          {Object.entries(experienceScenes)
            .filter(([key]) => key !== "general")
            .map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
        </select>
      </label>
      {scene !== "general" && (
        <p className="xj-muted">
          以后聊到这个场景并想找办法时，可以在回答下方回看这条经验。
        </p>
      )}
      <div className="xj-row">
        <button
          type="submit"
          className="xj-primary"
          disabled={busy || !text.trim()}
        >
          保存经验
        </button>
        <button type="button" disabled={busy} onClick={onClose}>
          取消
        </button>
      </div>
    </form>
  );
}

export function SaveExperience({ actionId }: { actionId: string }) {
  const { experiences, busy } = useCompanion();
  const [editing, setEditing] = useState(false);
  if (experiences.some((item) => item.id === actionId)) {
    return (
      <p className="xj-muted" role="status">
        已记入「我的应对经验」。
      </p>
    );
  }
  return editing ? (
    <ExperienceEditor actionId={actionId} onClose={() => setEditing(false)} />
  ) : (
    <button disabled={busy} onClick={() => setEditing(true)}>
      记为我的经验
    </button>
  );
}

function ExperienceCard({
  experience,
  hasPending,
}: {
  experience: PersonalExperience;
  hasPending: boolean;
}) {
  const { mutate, busy } = useCompanion();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const path = `/experiences/${experience.id}`;
  return (
    <article className="xj-experience">
      <span className="xj-tag">{experienceScenes[experience.scene]}</span>
      {editing ? (
        <ExperienceEditor
          actionId={experience.id}
          experience={experience}
          onClose={() => setEditing(false)}
        />
      ) : (
        <>
          <p className="xj-experience-text">{experience.text}</p>
          {deleting ? (
            <div className="xj-row">
              <button
                disabled={busy}
                onClick={() => void mutate(path, "DELETE")}
              >
                确认删除这条经验
              </button>
              <button disabled={busy} onClick={() => setDeleting(false)}>
                保留
              </button>
            </div>
          ) : (
            <div className="xj-row">
              <button
                disabled={busy || hasPending}
                onClick={() => void mutate(`${path}/reuse`, "POST")}
              >
                用作这次的小步骤
              </button>
              <button disabled={busy} onClick={() => setEditing(true)}>
                编辑
              </button>
              <button disabled={busy} onClick={() => setDeleting(true)}>
                删除
              </button>
            </div>
          )}
        </>
      )}
    </article>
  );
}

export function ExperienceLibrary() {
  const { experiences, actions } = useCompanion();
  const hasPending = actions.some((action) => action.status === "pending");
  return (
    <details className="xj-card xj-experience-library">
      <summary>
        我的应对经验 <span>{experiences.length} 条</span>
      </summary>
      {!experiences.length && (
        <p className="xj-muted">
          完成一个小步骤后，点「记为我的经验」，写下对你有用的做法。
        </p>
      )}
      {hasPending && experiences.length > 0 && (
        <p className="xj-muted">
          完成或跳过当前的小步骤后，就可以再试一条经验。
        </p>
      )}
      {experiences.map((experience) => (
        <ExperienceCard
          key={experience.id}
          experience={experience}
          hasPending={hasPending}
        />
      ))}
    </details>
  );
}
