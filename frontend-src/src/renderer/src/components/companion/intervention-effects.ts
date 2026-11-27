import type {
  ActionItem,
  ActionMethod,
  ActionPlan,
  ActionTracking,
  Turn,
} from "./types";
import { actionMethods, dimensions } from "./types";

export const sceneWords = {
  speaking: /答辩|面试|发言|汇报|演讲|开场白|上台|自我介绍/,
  study: /复习|学习|考试|作业|备考|论文|任务|项目进度/,
  relationships: /室友|舍友|同学|朋友|伴侣|家人|同事|组长|小组分工/,
  daily: /早起|起床|睡前|作息|入睡|午休|熬夜/,
};

export function eligibleReply(question: string, turn: Turn) {
  return !(
    !question ||
    turn.final_strategy !== "collaborative_problem_solving" ||
    (turn.intent?.primary !== "seeking_practical_help" &&
      turn.intent?.advice_preference !== "requested" &&
      turn.support_mode !== "solve") ||
    turn.generation !== "completed" ||
    turn.feedback === "unhelpful" ||
    turn.state_estimate?.risk_level !== "low" ||
    turn.intent?.advice_preference === "declined" ||
    turn.trace.source === "safety_gate" ||
    turn.trace.coordination?.winner_role === "safety" ||
    turn.trace.late_output_flag ||
    turn.playback === "interrupted" ||
    turn.trace.output_policy_override ||
    turn.trace.output_safety_override
  );
}

export function scorePair(tracking: ActionTracking) {
  return `${dimensions[tracking.dimension]} · 开始前 ${tracking.before ?? "未记录"} → 复评 ${tracking.after ?? "未记录"}`;
}

export const reviewWindow = { min: 10, max: 30 };
export function inReviewWindow(track: ActionTracking) {
  const minutes =
    (Date.parse(track.reviewed_at || "") - Date.parse(track.started_at)) /
    60000;
  return minutes >= reviewWindow.min && minutes <= reviewWindow.max;
}

const steps = {
  task_split: "把眼前的任务拆开，只写下第一步。",
  breathing: "留一点时间，留意几次自然的呼吸。",
  short_break: "暂停手上的事，给自己一个短暂的休息。",
};

function median(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return (sorted[middle] + sorted[Math.floor((sorted.length - 1) / 2)]) / 2;
}

export function recommendStep(
  actions: ActionItem[],
  question: string,
  turn: Turn,
) {
  if (!eligibleReply(question, turn) || turn.history_invalidated) return;
  const scenes = (
    Object.keys(sceneWords) as (keyof typeof sceneWords)[]
  ).filter((key) => sceneWords[key].test(question));
  if (scenes.length !== 1) return;
  const scene = scenes[0];
  const state = turn.state_estimate;
  if (!state) return;
  const observed = (state.observed_dimensions || [])
    .filter((d) => state.emotion?.[d] != null)
    .sort((a, b) => state.emotion[b]! - state.emotion[a]!);
  const dimension = observed[0];
  if (
    !dimension ||
    state.emotion[dimension]! <= 0 ||
    (observed[1] && state.emotion[dimension] === state.emotion[observed[1]])
  )
    return;
  const current = state.emotion[dimension]! * 10;
  const methods = new Map<
    Exclude<ActionMethod, "other">,
    { completed: number[]; skipped: number[] }
  >();
  for (const action of actions) {
    const t = action.tracking;
    if (
      !t ||
      t.method === "other" ||
      t.scene !== scene ||
      t.dimension !== dimension ||
      action.status === "pending" ||
      Boolean(action.synthetic) !== Boolean(turn.synthetic) ||
      t.before == null ||
      t.after == null ||
      Math.abs(t.before - current) > 2 ||
      !inReviewWindow(t) ||
      !(Date.parse(t.reviewed_at!) < Date.parse(turn.timestamp))
    )
      continue;
    const group = methods.get(t.method) || {
      completed: [] as number[],
      skipped: [] as number[],
    };
    group[action.status].push(t.before - t.after);
    methods.set(t.method, group);
  }

  const candidates = Array.from(methods.entries())
    .flatMap(([method, { completed, skipped }]) => {
      if (completed.length < 3) return [];
      const improved = completed.filter((v) => v > 0).length;
      const typical = median(completed);
      if (improved / completed.length < 2 / 3 || typical < 1) return [];
      const skippedChange = skipped.length ? median(skipped) : null;
      if (skippedChange !== null && skippedChange >= typical) return [];
      const rank =
        typical - (skipped.length >= 2 ? Math.max(0, skippedChange!) : 0);
      const plan: ActionPlan = { method, dimension, scene };
      return [
        {
          plan,
          text: steps[method],
          rank,
          improved,
          typical,
          completed: completed.length,
          skipped: skipped.length,
          skippedChange,
        },
      ];
    })
    .sort((a, b) => b.rank - a.rank || b.completed - a.completed);
  if (
    !candidates.length ||
    (candidates[1]?.rank === candidates[0].rank &&
      candidates[1].completed === candidates[0].completed)
  )
    return;
  return candidates[0];
}

export function evidenceText(
  item: NonNullable<ReturnType<typeof recommendStep>>,
) {
  const label = dimensions[item.plan.dimension];
  const base = `在起始${label}相近的记录里，你完成「${actionMethods[item.plan.method]}」共 ${item.completed} 次，其中 ${item.improved} 次复评分数更低，降幅中位数为 ${Number(item.typical.toFixed(2))} 分。`;
  if (item.skippedChange == null) return base + "尚无可比较的跳过记录。";
  const change =
    item.skippedChange === 0
      ? "持平"
      : item.skippedChange > 0
        ? `下降 ${Number(item.skippedChange.toFixed(2))} 分`
        : `上升 ${Number((-item.skippedChange).toFixed(2))} 分`;
  return base + `另有 ${item.skipped} 次跳过后的复评，变化中位数为${change}。`;
}
