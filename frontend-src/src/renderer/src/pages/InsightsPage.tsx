import { useMemo, useState } from "react";
import { useCompanion } from "@/components/companion/companion-context";
import {
  RecordCard,
  Trends,
} from "@/components/companion/companion-panel";
import { dimensions } from "@/components/companion/types";
import type { Dimension } from "@/components/companion/types";
import { PageShell } from "./page-shell";

const dimMeta: {
  key: Dimension;
  label: string;
  tone: "amber" | "violet" | "cyan";
}[] = [
  { key: "stress", label: "压力", tone: "amber" },
  { key: "anxiety", label: "焦虑感", tone: "violet" },
  { key: "low_mood", label: "低落感", tone: "cyan" },
];

function DarkCheckInCard() {
  const { mutate, busy } = useCompanion();
  const [values, setValues] = useState<Partial<Record<Dimension, number>>>({});
  const [blindPaired, setBlindPaired] = useState(false);
  const [notice, setNotice] = useState("");
  const activeCount = Object.keys(values).length;

  const toggle = (dim: Dimension) => {
    setNotice("");
    setValues((prev) => {
      const next = { ...prev };
      if (next[dim] !== undefined) delete next[dim];
      else next[dim] = 0.5;
      return next;
    });
  };

  return (
    <section className="xp-glass xp-checkin">
      <div className="xp-card-head">
        <h2>此刻感受</h2>
      </div>

      <div className="xp-dim-list">
        {dimMeta.map(({ key, label, tone }) => {
          const val = values[key];
          const active = val !== undefined;
          const score = active ? Number((val * 10).toFixed(1)) : 5;
          return (
            <div
              key={key}
              className={`xp-dim-card is-${tone}${active ? " is-active" : ""}`}
            >
              <button
                type="button"
                className="xp-dim-toggle"
                aria-pressed={active}
                onClick={() => toggle(key)}
              >
                <span className="xp-dim-dot" aria-hidden="true" />
                <span className="xp-dim-title">
                  <strong>{label}</strong>
                </span>
                {active && <span className="xp-dim-value">{score} / 10</span>}
              </button>
              {active && (
                <div className="xp-dim-slider">
                  <input
                    aria-label={`${label}分数`}
                    type="range"
                    min="0"
                    max="10"
                    step="1"
                    value={score}
                    onChange={(e) =>
                      setValues((prev) => ({
                        ...prev,
                        [key]: Number(e.target.value) / 10,
                      }))
                    }
                  />
                  <div className="xp-dim-scale" aria-hidden="true">
                    <span>0</span>
                    <span>5</span>
                    <span>10</span>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>

      <label className="xp-check" style={{ marginTop: "0.75rem" }}>
        <input
          type="checkbox"
          checked={blindPaired}
          onChange={(e) => setBlindPaired(e.target.checked)}
        />
        <span>作为本轮盲评自报提交（提交前不展示系统估计值）</span>
      </label>

      <div className="xp-checkin-foot">
        <button
          type="button"
          className="xp-primary"
          disabled={busy || activeCount === 0}
          onClick={async () => {
            const endpoint = blindPaired ? "/paired-reports" : "/states";
            if (
              await mutate(endpoint, "POST", {
                timestamp: new Date().toISOString(),
                emotion: values,
              })
            ) {
              setValues({});
              setNotice(blindPaired ? "已记录（盲评配对）" : "已记录");
            }
          }}
        >
          {busy ? "保存中…" : "记下这一刻"}
        </button>
        {notice && (
          <span role="status" className="xp-success">
            {notice}
          </span>
        )}
      </div>
    </section>
  );
}

export function InsightsPage() {
  const c = useCompanion();
  const [dimension, setDimension] = useState<Dimension>("stress");
  const [epScene, setEpScene] = useState<"speaking" | "study" | "relationships" | "daily" | "general">("study");
  const [epSummary, setEpSummary] = useState("");
  const [epQuote, setEpQuote] = useState("");
  const [epCoping, setEpCoping] = useState("");
  const [epNotice, setEpNotice] = useState("");
  const isRecords = c.tab === "records";

  const stats = useMemo(() => {
    const weekAgo = Date.now() - 7 * 24 * 3600 * 1000;
    const days = new Set(
      c.records
        .filter((r) => Date.parse(r.state.timestamp) >= weekAgo)
        .map((r) => new Date(r.state.timestamp).toDateString()),
    );
    const latest = c.records[0]?.state.timestamp;
    return {
      total: c.records.length,
      days: days.size,
      latest: latest
        ? new Date(latest).toLocaleString("zh-CN", {
            timeZone: "Asia/Shanghai",
            hour12: false,
            month: "numeric",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
          })
        : null,
    };
  }, [c.records]);

  const pills = [
    { label: "累计", value: `${stats.total} 条`, accent: "cyan" as const },
    { label: "本周", value: `${stats.days} / 7 天`, accent: "amber" as const },
    ...(stats.latest ? [{ label: "最近", value: stats.latest }] : []),
  ];

  return (
    <PageShell
      art="/ui-art/insights-banner.jpg"
      title="我的心迹"
      pills={pills}
      actions={
        <div className="xp-seg" role="tablist" aria-label="心迹视图">
          <button
            type="button"
            role="tab"
            aria-selected={!isRecords}
            onClick={() => c.setTab("trend")}
          >
            打卡与趋势
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={isRecords}
            onClick={() => c.setTab("records")}
          >
            历史明细
          </button>
        </div>
      }
    >
      {c.error && (
        <div className="xp-alert" role="alert">
          {c.error}
          <button type="button" onClick={() => void c.refresh()}>
            重试
          </button>
        </div>
      )}

      {!isRecords ? (
        <div className="xp-insights-grid">
          <div className="xp-insights-left">
            <DarkCheckInCard />
            {c.records.length > 0 && c.review.length > 0 && (
              <section className="xp-glass xp-review-box">
                <h3>本周摘要</h3>
                <ul>
                  {c.review.map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              </section>
            )}
          </div>

          <div className="xp-insights-right">
            <div className="xp-dim-pills" role="group" aria-label="选择观察维度">
              {(Object.keys(dimensions) as Dimension[]).map((d) => (
                <button
                  key={d}
                  type="button"
                  aria-pressed={dimension === d}
                  onClick={() => setDimension(d)}
                >
                  {dimensions[d]}
                </button>
              ))}
            </div>
            <div className="xj xp-dark-xj">
              <Trends dimension={dimension} setDimension={setDimension} compact />
            </div>
          </div>
        </div>
      ) : (
        <div className="xj xp-dark-xj">
          <section className="xp-glass" style={{ marginBottom: 16, padding: 14 }}>
            <h3>个人情景记忆（可新建、核验与删改）</h3>
            <form
              className="xp-form"
              style={{ marginBottom: 12 }}
              onSubmit={async (e) => {
                e.preventDefault();
                setEpNotice("");
                if (!epSummary.trim() || !epQuote.trim()) return;
                if (
                  await c.mutate("/episodes", "POST", {
                    scene: epScene,
                    event_summary: epSummary.trim(),
                    user_quote: epQuote.trim(),
                    coping_method: epCoping.trim() || null,
                    emotion_dimensions: [dimension],
                  })
                ) {
                  setEpSummary("");
                  setEpQuote("");
                  setEpCoping("");
                  setEpNotice("已新增情景记忆");
                }
              }}
            >
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <select
                  aria-label="记忆场景"
                  value={epScene}
                  onChange={(e) => setEpScene(e.target.value as typeof epScene)}
                >
                  <option value="study">学习与任务</option>
                  <option value="speaking">发言与表达</option>
                  <option value="relationships">人际相处</option>
                  <option value="daily">日常作息</option>
                  <option value="general">仅自己翻看</option>
                </select>
                <input
                  aria-label="事件摘要"
                  placeholder="事件摘要（如：课堂展示前紧张）"
                  value={epSummary}
                  onChange={(e) => setEpSummary(e.target.value)}
                />
                <input
                  aria-label="原话记录"
                  placeholder="我的原话或当时想法"
                  value={epQuote}
                  onChange={(e) => setEpQuote(e.target.value)}
                />
                <input
                  aria-label="应对做法"
                  placeholder="应对做法（可选）"
                  value={epCoping}
                  onChange={(e) => setEpCoping(e.target.value)}
                />
                <button
                  type="submit"
                  className="xp-primary"
                  disabled={c.busy || !epSummary.trim() || !epQuote.trim()}
                >
                  新增记忆
                </button>
              </div>
              {epNotice && (
                <span role="status" className="xp-success">
                  {epNotice}
                </span>
              )}
            </form>
            {c.episodes.length > 0 && (
              <div className="xp-records-grid">
                {c.episodes.map((ep) => (
                  <article key={ep.id} className="xp-glass" style={{ padding: 12 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                      <strong>{ep.event_summary}</strong>
                      <span>{ep.scene}</span>
                    </div>
                    <p style={{ opacity: 0.9, margin: "6px 0" }}>原话：{ep.user_quote}</p>
                    {ep.coping_method && <p style={{ margin: "4px 0" }}>应对：{ep.coping_method}</p>}
                    {ep.score_diff !== null && ep.score_diff !== undefined && (
                      <p style={{ margin: "4px 0" }}>
                        前后自报变化：{ep.before_score} → {ep.after_score}（{ep.score_diff >= 0 ? "+" : ""}{ep.score_diff}）
                      </p>
                    )}
                    <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                      <button
                        type="button"
                        disabled={c.busy}
                        onClick={() => {
                          const next = window.prompt("修改事件描述", ep.event_summary);
                          if (next && next.trim()) {
                            void c.mutate(`/episodes/${ep.id}`, "PATCH", { event_summary: next.trim() });
                          }
                        }}
                      >
                        纠正
                      </button>
                      <button
                        type="button"
                        disabled={c.busy}
                        onClick={() => void c.mutate(`/episodes/${ep.id}`, "DELETE")}
                      >
                        删除
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
          {c.records.length ? (
            <div className="xp-records-grid">
              {c.records.map((r) => (
                <RecordCard key={r.id} record={r} />
              ))}
            </div>
          ) : (
            <div className="xp-empty-hero">
              <img src="/ppt-assets/bunny-book.png" alt="" aria-hidden="true" />
              <h3>暂无记录</h3>
              <button
                type="button"
                className="xp-primary"
                onClick={() => c.setTab("trend")}
              >
                记一笔
              </button>
            </div>
          )}
        </div>
      )}
    </PageShell>
  );
}
