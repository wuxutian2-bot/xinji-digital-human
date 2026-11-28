import { useEffect } from "react";
import { formatDistanceToNow } from "date-fns";
import { zhCN } from "date-fns/locale";
import { FiMessageSquare, FiTrash2 } from "react-icons/fi";
import { useCompanion } from "@/components/companion/companion-context";
import { Actions } from "@/components/companion/companion-panel";
import { useChatHistory } from "@/context/chat-history-context";
import { useWebSocket } from "@/context/websocket-context";
import { useRouter } from "@/router";
import { PageShell } from "./page-shell";

export function JourneyPage() {
  const c = useCompanion();
  const { navigate } = useRouter();
  const { sendMessage } = useWebSocket();
  const { historyList, currentHistoryUid, messages } = useChatHistory();

  useEffect(() => {
    if (c.connected) sendMessage({ type: "fetch-history-list" });
  }, [c.connected, sendMessage]);

  const pending = c.actions.filter((a) => a.status === "pending").length;
  const done = c.actions.filter((a) => a.status === "completed").length;

  const preview = (uid: string, content?: string, timestamp?: string | null) => {
    if (uid === currentHistoryUid && messages.length) {
      const last = messages[messages.length - 1];
      return { content: last.content, timestamp: last.timestamp };
    }
    return { content, timestamp };
  };

  const open = (uid: string) => {
    if (uid !== currentHistoryUid)
      sendMessage({ type: "fetch-and-set-history", history_uid: uid });
    navigate("/chat");
  };

  const remove = (uid: string) => {
    if (uid === currentHistoryUid) {
      window.alert("正在使用的对话不能删除，请先新建或切换到另一段对话。");
      return;
    }
    if (!window.confirm("确定删除这段聊天吗？删除后无法恢复。")) return;
    sendMessage({ type: "delete-history", history_uid: uid });
  };

  return (
    <PageShell
      art="/ui-art/journey-banner.jpg"
      title="我的成长"
      pills={[
        { label: "待尝试", value: pending, accent: "amber" },
        { label: "已完成", value: done, accent: "cyan" },
        { label: "经验", value: `${c.experiences.length} 条`, accent: "violet" },
        { label: "对话", value: `${historyList.length} 段` },
      ]}
    >
      <div className="xp-columns">
        <section className="xp-column-main" aria-labelledby="xp-actions-title">
          <div className="xp-section-head">
            <h2 id="xp-actions-title">小步骤与经验</h2>
            <button
              type="button"
              className="xp-ghost-link"
              onClick={() => navigate("/chat")}
            >
              回到陪伴 →
            </button>
          </div>
          {c.error && (
            <div className="xp-alert" role="alert">
              {c.error}
              <button type="button" onClick={() => void c.refresh()}>
                重试
              </button>
            </div>
          )}
          <div className="xj xp-dark-xj">
            <Actions compact />
          </div>
        </section>

        <aside className="xp-column-side" aria-labelledby="xp-history-title">
          <div className="xp-section-head">
            <h2 id="xp-history-title">历史会话</h2>
          </div>
          {historyList.length === 0 ? (
            <div className="xp-empty-hero is-compact">
              <img src="/ppt-assets/scroll.png" alt="" aria-hidden="true" />
              <h3>暂无历史对话</h3>
              <button
                type="button"
                className="xp-secondary"
                onClick={() => navigate("/chat")}
              >
                开启对话
              </button>
            </div>
          ) : (
            <div className="xp-history">
              {historyList.map((h) => {
                const view = preview(
                  h.uid,
                  h.latest_message?.content,
                  h.timestamp,
                );
                const current = h.uid === currentHistoryUid;
                return (
                  <article
                    key={h.uid}
                    className="xp-history-item"
                    aria-current={current ? "true" : undefined}
                  >
                    <button type="button" onClick={() => open(h.uid)}>
                      <span className="xp-history-top">
                        <FiMessageSquare aria-hidden="true" />
                        <small>
                          {current ? "当前 · " : ""}
                          {view.timestamp
                            ? formatDistanceToNow(new Date(view.timestamp), {
                                addSuffix: true,
                                locale: zhCN,
                              })
                            : "刚刚"}
                        </small>
                      </span>
                      <span className="xp-history-text">
                        {view.content || "还没有消息"}
                      </span>
                    </button>
                    <button
                      type="button"
                      className="xp-icon-button"
                      aria-label="删除这段聊天"
                      onClick={() => remove(h.uid)}
                    >
                      <FiTrash2 aria-hidden="true" />
                    </button>
                  </article>
                );
              })}
            </div>
          )}
        </aside>
      </div>
    </PageShell>
  );
}
