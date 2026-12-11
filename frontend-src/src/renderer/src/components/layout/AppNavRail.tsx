import { useEffect } from "react";
import {
  FiActivity,
  FiCompass,
  FiGitMerge,
  FiLogOut,
  FiMessageCircle,
  FiSettings,
  FiShield,
} from "react-icons/fi";
import type { IconType } from "react-icons";
import { useRouter } from "@/router";
import type { RoutePath } from "@/router";
import { useAuth } from "@/context/auth-context";
import { ThemeSwitcher } from "./ThemeSwitcher";

const items: { path: RoutePath; label: string; icon: IconType }[] = [
  { path: "/chat", label: "陪伴", icon: FiMessageCircle },
  { path: "/insights", label: "心迹", icon: FiActivity },
  { path: "/journey", label: "成长", icon: FiCompass },
  { path: "/replay", label: "仲裁", icon: FiGitMerge },
  { path: "/settings", label: "我的心迹", icon: FiSettings },
];
const adminItem = { path: "/admin", label: "管理", icon: FiShield } as const;

/** Global navigation: left rail on desktop, bottom bar on narrow screens. */
export function AppNavRail({ pending = 0 }: { pending?: number }) {
  const { path, navigate } = useRouter();
  const auth = useAuth();
  const visibleItems = auth.multiUser && auth.isAdmin ? [...items, adminItem] : items;
  const name = auth.user?.display_name || "我";

  useEffect(() => {
    document.title = "心迹 · XINJI";
  }, []);

  return (
    <nav className="xp-rail" aria-label="心迹主导航">
      <button
        type="button"
        className="xp-rail-brand"
        aria-label="回到陪伴页面"
        onClick={() => navigate("/chat")}
      >
        <img src="/ppt-assets/witch-hat.png" alt="" aria-hidden="true" />
      </button>
      <ul className="xp-rail-list">
        {visibleItems.map(({ path: to, label, icon: Icon }) => (
          <li key={to}>
            <button
              type="button"
              className="xp-rail-item"
              aria-current={path === to ? "page" : undefined}
              onClick={() => navigate(to)}
            >
              <Icon aria-hidden="true" />
              <span>{label}</span>
              {to === "/journey" && pending > 0 && (
                <i className="xp-rail-badge" aria-label={`${pending} 个待尝试的小步骤`}>
                  {pending}
                </i>
              )}
            </button>
          </li>
        ))}
      </ul>
      <div className="xp-rail-user">
        <ThemeSwitcher variant="rail" />
        <button
          type="button"
          className="xp-rail-avatar"
          title={`${name} · 个人中心`}
          aria-label={`${name}，打开个人中心`}
          onClick={() => navigate("/settings")}
        >
          {name.slice(0, 1)}
        </button>
        {auth.multiUser && (
          <button
            type="button"
            className="xp-rail-logout"
            title="退出登录"
            aria-label="退出登录"
            onClick={() => void auth.logout()}
          >
            <FiLogOut aria-hidden="true" />
          </button>
        )}
      </div>
    </nav>
  );
}
