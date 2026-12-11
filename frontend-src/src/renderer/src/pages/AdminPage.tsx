import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { FiRefreshCw } from "react-icons/fi";
import { useAuth } from "@/context/auth-context";
import type { AuthUser, RegistrationMode } from "@/context/auth-context";
import { defaultBaseUrl } from "@/context/websocket-context";
import { PageShell } from "./page-shell";

type NodeStatus = { online: boolean; latency_ms: number | null };
type DialogueRoutes = {
  local_orpo: number;
  fallback_deepseek: number;
  local_busy_declined_cloud: number;
};
type VoiceRoutes = { breeze: number; fallback_edge: number; silent: number };
type SwitchTime = { last_switch_at: number | null };
type Overview = {
  total_users: number;
  active_users: number;
  disabled_users: number;
  admin_count: number;
  active_sessions: number;
  websocket_connections: number;
  registration_mode: RegistrationMode;
  active_invite_codes: number;
  uptime_seconds: number;
  disk_free_bytes: number;
  nodes: { orpo: NodeStatus; breeze: NodeStatus };
  routing: {
    dialogue: DialogueRoutes & SwitchTime;
    tts: VoiceRoutes & SwitchTime;
  };
};
type AdminUser = AuthUser & {
  role: "user" | "admin";
  disabled: boolean;
  deletion_pending: boolean;
  active_sessions: number;
};
type Invite = {
  code: string;
  note: string;
  max_uses: number;
  used_count: number;
  expires_at: string | null;
  disabled: boolean;
  active: boolean;
};
type Dashboard = { overview: Overview; users: AdminUser[]; invites: Invite[] };
type Action = {
  title: string;
  description?: string;
  label: string;
  dangerous?: boolean;
  fields?: "account" | "password";
  submit: (form: FormData) => Promise<unknown>;
};

const registrationModes: Record<RegistrationMode, string> = {
  open: "开放注册",
  invite_only: "仅邀请码",
  closed: "关闭注册",
};
const number = new Intl.NumberFormat("zh-CN");
const date = new Intl.DateTimeFormat("zh-CN", {
  dateStyle: "medium",
  timeStyle: "short",
});
const formatDate = (value: string | null) =>
  value ? date.format(new Date(value)) : "—";
const message = (error: unknown) =>
  error instanceof Error ? error.message : "操作未完成，请稍后重试。";

function formatUptime(seconds: number) {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days) return `${days} 天 ${hours} 小时`;
  if (hours) return `${hours} 小时 ${minutes} 分钟`;
  return minutes ? `${minutes} 分钟` : `${seconds} 秒`;
}

function AdminSection({
  id,
  title,
  tools,
  children,
}: {
  id: string;
  title: string;
  tools?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="xp-glass xp-admin-section" aria-labelledby={id}>
      <div className="xp-section-head xp-admin-head">
        <h2 id={id}>{title}</h2>
        {tools}
      </div>
      {children}
    </section>
  );
}

function DashboardOverview({ overview }: { overview: Overview }) {
  const { nodes, routing } = overview;
  const stats = [
    [
      "总用户",
      number.format(overview.total_users),
      `${overview.active_users} 启用 · ${overview.disabled_users} 停用 · ${overview.admin_count} 活跃管理员`,
    ],
    [
      "实时连接",
      number.format(overview.websocket_connections),
      `${overview.active_sessions} 个有效登录会话`,
    ],
    ["磁盘余量", `${(overview.disk_free_bytes / 1024 ** 3).toFixed(1)} GiB`],
    ["服务运行时长", formatUptime(overview.uptime_seconds)],
  ];
  return (
    <>
      <dl className="xp-admin-stats">
        {stats.map(([label, value, detail]) => (
          <div className="xp-admin-stat" key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
            {detail && <dd className="xp-admin-detail">{detail}</dd>}
          </div>
        ))}
      </dl>
      <div className="xp-admin-services">
        <div className="xp-admin-stat">
          <h3>本地 GPU 节点</h3>
          {(
            [
              ["ORPO", nodes.orpo],
              ["Breeze", nodes.breeze],
            ] as const
          ).map(([label, node]) => (
            <div className="xp-admin-service" key={label}>
              <strong>{label}</strong>
              <span className="xp-admin-node" data-online={node.online}>
                {node.online ? "在线" : "离线"}
                {node.latency_ms !== null && ` · ${node.latency_ms} ms`}
              </span>
            </div>
          ))}
        </div>
        <RouteCounts
          title="对话路由次数"
          entries={[
            ["本地 ORPO", routing.dialogue.local_orpo],
            ["DeepSeek 兜底", routing.dialogue.fallback_deepseek],
            [
              "本地不可用且未授权云端",
              routing.dialogue.local_busy_declined_cloud,
            ],
          ]}
          switchedAt={routing.dialogue.last_switch_at}
        />
        <RouteCounts
          title="语音路由次数"
          entries={[
            ["Breeze", routing.tts.breeze],
            ["Edge 兜底", routing.tts.fallback_edge],
            ["静默", routing.tts.silent],
          ]}
          switchedAt={routing.tts.last_switch_at}
        />
      </div>
    </>
  );
}

function RouteCounts({
  title,
  entries,
  switchedAt,
}: {
  title: string;
  entries: [string, number][];
  switchedAt: number | null;
}) {
  return (
    <div className="xp-admin-stat">
      <h3>{title}</h3>
      <dl>
        {entries.map(([label, value]) => (
          <div className="xp-admin-service" key={label}>
            <dt>{label}</dt>
            <dd>{number.format(value)}</dd>
          </div>
        ))}
      </dl>
      <p className="xp-admin-detail">
        最近切换 {switchedAt === null ? "—" : date.format(switchedAt * 1000)}
      </p>
    </div>
  );
}

function ActionDialog({
  action,
  pending,
  error,
  onSubmit,
  onClose,
}: {
  action: Action;
  pending: boolean;
  error: string;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      className="xp-admin-dialog xp-glass"
      ref={dialog}
      aria-labelledby="admin-dialog-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!pending) onClose();
      }}
    >
      <form className="xp-form" onSubmit={onSubmit}>
        <h2 id="admin-dialog-title">{action.title}</h2>
        {action.description && <p className="xp-muted">{action.description}</p>}
        {action.fields === "account" && (
          <>
            <label>
              邮箱
              <input
                name="username"
                type="email"
                inputMode="email"
                autoComplete="off"
                maxLength={128}
                placeholder="如 name@qq.com、@163.com、@gmail.com、@outlook.com"
                required
              />
            </label>
            <label>
              用户名 / 昵称（选填，可用中文）
              <input
                name="display_name"
                autoComplete="off"
                maxLength={32}
                placeholder="可用中文，留空默认取邮箱前缀"
              />
            </label>
            <label>
              角色
              <select name="role">
                <option value="user">普通用户</option>
                <option value="admin">管理员</option>
              </select>
            </label>
          </>
        )}
        {action.fields && (
          <label>
            {action.fields === "account" ? "初始密码" : "新密码"}
            <input
              name="password"
              type="password"
              autoComplete="new-password"
              minLength={8}
              maxLength={128}
              required
            />
          </label>
        )}
        {error && (
          <p className="xp-error" role="alert">
            {error}
          </p>
        )}
        <div className="xp-admin-controls">
          <button
            type="button"
            className="xp-secondary"
            onClick={onClose}
            disabled={pending}
          >
            取消
          </button>
          <button
            type="submit"
            className={action.dangerous ? "xp-danger-button" : "xp-primary"}
            disabled={pending}
          >
            {pending ? "处理中…" : action.label}
          </button>
        </div>
      </form>
    </dialog>
  );
}

export function AdminPage() {
  const { user, refreshAuth } = useAuth();
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [action, setAction] = useState<Action | null>(null);
  const [dialogError, setDialogError] = useState("");

  const request = useCallback(
    async <T,>(
      path: string,
      method = "GET",
      body?: unknown,
      signal?: AbortSignal,
    ): Promise<T> => {
      const response = await fetch(`${defaultBaseUrl}/api/admin${path}`, {
        method,
        credentials: "include",
        cache: "no-store",
        signal,
        headers:
          body === undefined
            ? undefined
            : { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        if (response.status === 401 || response.status === 403)
          void refreshAuth();
        throw new Error(
          typeof data?.detail === "string"
            ? data.detail
            : "无法完成请求，请稍后重试。",
        );
      }
      return data as T;
    },
    [refreshAuth],
  );

  const refresh = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError("");
      try {
        const [overview, accounts, inviteCodes] = await Promise.all([
          request<Overview>("/overview", "GET", undefined, signal),
          request<{ users: AdminUser[] }>("/users", "GET", undefined, signal),
          request<{ invites: Invite[] }>("/invites", "GET", undefined, signal),
        ]);
        if (!signal?.aborted)
          setDashboard({
            overview,
            users: accounts.users,
            invites: inviteCodes.invites,
          });
      } catch (problem) {
        if (!signal?.aborted) setError(message(problem));
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [request],
  );

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  const mutate = async (
    operation: () => Promise<unknown>,
    success: string,
    failure = setError,
  ) => {
    setSaving(true);
    failure("");
    setNotice("");
    try {
      await operation();
      setAction(null);
      setNotice(success);
      await refresh();
    } catch (problem) {
      failure(message(problem));
      if (action?.label === "删除账号") await refresh();
    } finally {
      setSaving(false);
    }
  };

  const openAction = (next: Action) => {
    setDialogError("");
    setAction(next);
  };
  const createAccount = () =>
    openAction({
      title: "新建账号",
      label: "创建账号",
      fields: "account",
      submit: (form) =>
        request("/users", "POST", {
          username: String(form.get("username")).trim(),
          password: form.get("password"),
          display_name: String(form.get("display_name")).trim() || null,
          role: form.get("role"),
        }),
    });
  const createInvite = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    void mutate(async () => {
      await request("/invites", "POST", {
        note: form.get("note"),
        max_uses: Number(form.get("max_uses")),
        expires_days: form.get("expires_days")
          ? Number(form.get("expires_days"))
          : null,
      });
      element.reset();
    }, "邀请码已生成。");
  };
  const copyInvite = async (code: string) => {
    setError("");
    setNotice("");
    try {
      await navigator.clipboard.writeText(code);
      setNotice("邀请码已复制。");
    } catch {
      setError("无法访问剪贴板，请选中邀请码后手动复制。");
    }
  };

  const busy = loading || saving;
  const overview = dashboard?.overview;
  const search = query.trim().toLocaleLowerCase();
  const users =
    dashboard?.users.filter((account) =>
      [account.username, account.display_name].some((value) =>
        value.toLocaleLowerCase().includes(search),
      ),
    ) ?? [];

  return (
    <PageShell
      art="/ui-art/settings-banner.jpg"
      title="管理员后台"
      actions={
        <button
          type="button"
          className="xp-secondary xp-admin-refresh"
          onClick={() => void refresh()}
          disabled={busy}
        >
          <FiRefreshCw aria-hidden="true" />{" "}
          {loading ? "正在刷新…" : "刷新数据"}
        </button>
      }
    >
      <div className="xp-admin" aria-busy={busy}>
        {error && (
          <p className="xp-error" role="alert">
            {error}
          </p>
        )}
        <div className="xp-admin-notice" role="status">
          {notice}
        </div>
        <AdminSection id="admin-overview" title="系统运行看板">
          {overview ? (
            <DashboardOverview overview={overview} />
          ) : (
            <p className="xp-muted">
              {loading ? "正在读取运行数据…" : "运行数据暂不可用。"}
            </p>
          )}
        </AdminSection>

        <AdminSection
          id="admin-registration"
          title="注册门禁与邀请码"
          tools={
            overview && (
              <span className="xp-badge-soft">
                {overview.active_invite_codes} 个可用邀请码
              </span>
            )
          }
        >
          <div className="xp-admin-modes" role="group" aria-label="注册模式">
            {(
              Object.entries(registrationModes) as [RegistrationMode, string][]
            ).map(([mode, label]) => (
              <button
                type="button"
                key={mode}
                className="xp-secondary"
                aria-pressed={overview?.registration_mode === mode}
                disabled={busy || !overview}
                onClick={() => {
                  if (mode !== overview?.registration_mode)
                    void mutate(
                      () =>
                        request("/registration", "PUT", {
                          registration_mode: mode,
                        }),
                      "注册模式已更新。",
                    );
                }}
              >
                {label}
              </button>
            ))}
          </div>
          <form
            className="xp-form xp-admin-invite-form"
            onSubmit={createInvite}
          >
            <label>
              备注（选填）
              <input name="note" maxLength={256} />
            </label>
            <label>
              可用次数
              <input
                name="max_uses"
                type="number"
                min={1}
                max={Number.MAX_SAFE_INTEGER}
                defaultValue={1}
                required
              />
            </label>
            <label>
              有效天数（选填）
              <input
                name="expires_days"
                type="number"
                min={1}
                placeholder="不限"
              />
            </label>
            <button
              type="submit"
              className="xp-primary"
              disabled={busy || !dashboard}
            >
              生成邀请码
            </button>
          </form>
          {dashboard &&
            (dashboard.invites.length ? (
              <div
                className="xp-admin-table-scroll"
                tabIndex={0}
                role="region"
                aria-label="邀请码列表"
              >
                <table className="xp-admin-table">
                  <thead>
                    <tr>
                      <th scope="col">邀请码</th>
                      <th scope="col">备注</th>
                      <th scope="col">已用 / 上限</th>
                      <th scope="col">到期时间</th>
                      <th scope="col">状态</th>
                      <th scope="col">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dashboard.invites.map((invite) => (
                      <tr key={invite.code}>
                        <th scope="row">
                          <code>{invite.code}</code>
                        </th>
                        <td>{invite.note || "—"}</td>
                        <td>
                          {invite.used_count} / {invite.max_uses}
                        </td>
                        <td>
                          {invite.expires_at
                            ? formatDate(invite.expires_at)
                            : "不限"}
                        </td>
                        <td>
                          {invite.disabled
                            ? "已停用"
                            : invite.active
                              ? "可用"
                              : invite.used_count >= invite.max_uses
                                ? "已用完"
                                : "已过期"}
                        </td>
                        <td>
                          <div className="xp-admin-controls">
                            <button
                              type="button"
                              className="xp-secondary"
                              onClick={() => void copyInvite(invite.code)}
                              disabled={!invite.active}
                            >
                              复制
                            </button>
                            <button
                              type="button"
                              className="xp-danger-button"
                              disabled={busy || invite.disabled}
                              onClick={() =>
                                openAction({
                                  title: "停用邀请码",
                                  description: `停用 ${invite.code} 后，新用户将无法用它注册。`,
                                  label: "确认停用",
                                  dangerous: true,
                                  submit: () =>
                                    request(
                                      `/invites/${encodeURIComponent(invite.code)}`,
                                      "DELETE",
                                    ),
                                })
                              }
                            >
                              停用
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="xp-muted">暂无邀请码。</p>
            ))}
        </AdminSection>

        <AdminSection
          id="admin-accounts"
          title="账号管理"
          tools={
            <div className="xp-admin-controls">
              <input
                className="xp-admin-search"
                type="search"
                aria-label="搜索账号"
                placeholder="搜索邮箱或用户名"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
              <button
                type="button"
                className="xp-primary"
                disabled={busy || !dashboard}
                onClick={createAccount}
              >
                新建账号
              </button>
            </div>
          }
        >
          {dashboard &&
            (users.length ? (
              <div
                className="xp-admin-table-scroll"
                tabIndex={0}
                role="region"
                aria-label="账号列表"
              >
                <table className="xp-admin-table">
                  <thead>
                    <tr>
                      <th scope="col">邮箱 / 账号</th>
                      <th scope="col">用户名 / 昵称</th>
                      <th scope="col">角色</th>
                      <th scope="col">状态</th>
                      <th scope="col">活跃会话</th>
                      <th scope="col">注册时间</th>
                      <th scope="col">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((account) => {
                      const target = `/users/${encodeURIComponent(account.id)}`;
                      const self = account.id === user?.id;
                      const locked = busy || self || account.deletion_pending;
                      const role = account.role === "admin" ? "user" : "admin";
                      return (
                        <tr key={account.id}>
                          <th scope="row">
                            {account.username}
                            {self && (
                              <small className="xp-muted">（当前账号）</small>
                            )}
                          </th>
                          <td>{account.display_name}</td>
                          <td>
                            {account.role === "admin" ? "管理员" : "普通用户"}
                          </td>
                          <td>
                            {account.deletion_pending
                              ? "待删除清理"
                              : account.disabled
                                ? "已禁用"
                                : "启用"}
                          </td>
                          <td>{account.active_sessions}</td>
                          <td>{formatDate(account.created_at)}</td>
                          <td>
                            <div className="xp-admin-controls xp-admin-row-actions">
                              <button
                                type="button"
                                className="xp-secondary"
                                disabled={locked}
                                onClick={() => {
                                  const submit = () =>
                                    request(target, "PATCH", {
                                      disabled: !account.disabled,
                                    });
                                  if (account.disabled)
                                    void mutate(submit, "账号已解封。");
                                  else
                                    openAction({
                                      title: `禁用 ${account.username}`,
                                      description:
                                        "账号将立即下线，并在解封前无法登录。",
                                      label: "确认禁用",
                                      dangerous: true,
                                      submit,
                                    });
                                }}
                              >
                                {account.disabled ? "解封" : "禁用"}
                              </button>
                              <button
                                type="button"
                                className="xp-secondary"
                                disabled={locked}
                                onClick={() =>
                                  openAction({
                                    title: `重置 ${account.username} 的密码`,
                                    description:
                                      "密码更新后，现有登录会话将全部失效。",
                                    label: "确认重置",
                                    dangerous: true,
                                    fields: "password",
                                    submit: (form) =>
                                      request(
                                        `${target}/reset-password`,
                                        "POST",
                                        { new_password: form.get("password") },
                                      ),
                                  })
                                }
                              >
                                重置密码
                              </button>
                              <button
                                type="button"
                                className="xp-secondary"
                                disabled={locked}
                                onClick={() =>
                                  openAction({
                                    title: `让 ${account.username} 下线`,
                                    description:
                                      "此操作会撤销该用户的全部登录会话。",
                                    label: "确认踢下线",
                                    dangerous: true,
                                    submit: () =>
                                      request(`${target}/kick`, "POST"),
                                  })
                                }
                              >
                                踢下线
                              </button>
                              <button
                                type="button"
                                className="xp-secondary"
                                disabled={locked}
                                onClick={() =>
                                  openAction({
                                    title:
                                      role === "admin"
                                        ? `授予 ${account.username} 管理员权限`
                                        : `撤销 ${account.username} 的管理员权限`,
                                    label: "确认变更角色",
                                    dangerous: true,
                                    submit: () =>
                                      request(target, "PATCH", { role }),
                                  })
                                }
                              >
                                {role === "admin" ? "设为管理员" : "撤销管理员"}
                              </button>
                              <button
                                type="button"
                                className="xp-danger-button"
                                disabled={busy || self}
                                onClick={() =>
                                  openAction({
                                    title: `删除 ${account.username} 的账号`,
                                    description:
                                      "账号及其个人数据将被永久删除。",
                                    label: "删除账号",
                                    dangerous: true,
                                    submit: () => request(target, "DELETE"),
                                  })
                                }
                              >
                                {account.deletion_pending ? "重试删除" : "删除"}
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="xp-muted">
                {search ? "没有匹配的账号。" : "暂无账号。"}
              </p>
            ))}
        </AdminSection>
      </div>
      {action && (
        <ActionDialog
          action={action}
          pending={saving}
          error={dialogError}
          onClose={() => setAction(null)}
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            void mutate(
              () => action.submit(form),
              "操作已完成。",
              setDialogError,
            );
          }}
        />
      )}
    </PageShell>
  );
}
