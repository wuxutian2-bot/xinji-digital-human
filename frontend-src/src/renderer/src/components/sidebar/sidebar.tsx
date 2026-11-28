/* eslint-disable react/require-default-props */
import { useEffect } from "react";
import { Box, Button } from "@chakra-ui/react";
import { FiSettings, FiChevronLeft } from "react-icons/fi";
import { sidebarStyles } from "./sidebar-styles";
import SettingUI from "./setting/setting-ui";
import ChatHistoryPanel from "./chat-history-panel";
import HistoryDrawer from "./history-drawer";
import { useSidebar } from "@/hooks/sidebar/use-sidebar";
import { InsightGlance } from "@/components/layout/insight-glance";

interface SidebarProps {
  isCollapsed?: boolean;
  onToggle: () => void;
}

function Sidebar({ isCollapsed = false, onToggle }: SidebarProps): JSX.Element {
  const { settingsOpen, onSettingsOpen, onSettingsClose, createNewHistory } =
    useSidebar();

  useEffect(() => {
    const openSettings = () => {
      if (isCollapsed) onToggle();
      onSettingsOpen();
    };
    window.addEventListener("xinji:open-settings", openSettings);
    return () => window.removeEventListener("xinji:open-settings", openSettings);
  }, [isCollapsed, onToggle, onSettingsOpen]);

  return (
    <Box {...sidebarStyles.sidebar.container(isCollapsed)}>
      <Button
        aria-label={isCollapsed ? "展开聊天与心迹" : "收起聊天与心迹"}
        {...sidebarStyles.sidebar.toggleButton}
        style={{ transform: isCollapsed ? "rotate(180deg)" : "rotate(0deg)" }}
        onClick={onToggle}
      >
        <FiChevronLeft />
      </Button>
      {!isCollapsed && !settingsOpen && (
        <Box {...sidebarStyles.sidebar.content}>
          <div className="xj xj-brand-bar">
            <div className="xj-brand-identity">
              <span className="xj-brand-mark" aria-hidden="true">
                <img src="/ppt-assets/witch-hat.png" alt="" />
              </span>
              <div className="xj-brand-titles">
                <strong>心迹 · XINJI</strong>
              </div>
              <img
                className="xj-brand-floating-sticker"
                src="/ppt-assets/chat-bubbles.png"
                alt=""
                aria-hidden="true"
              />
            </div>
            <div className="xj-chat-tools">
              <HistoryDrawer>
                <button aria-label="聊天记录" title="查看历史对话">
                  <img src="/ppt-assets/scroll.png" alt="" aria-hidden="true" />
                  <span>历史会话</span>
                </button>
              </HistoryDrawer>
              <button
                aria-label="新建聊天"
                title="开启新的倾诉对话"
                onClick={createNewHistory}
              >
                <img src="/ppt-assets/magic-wand.png" alt="" aria-hidden="true" />
                <span>新对话</span>
              </button>
              <button
                aria-label="设置"
                title="系统与模型设置"
                onClick={onSettingsOpen}
              >
                <FiSettings />
              </button>
            </div>
          </div>
          <InsightGlance />
          <ChatHistoryPanel />
        </Box>
      )}
      {!isCollapsed && settingsOpen && (
        <SettingUI
          open={settingsOpen}
          onClose={onSettingsClose}
          onToggle={onToggle}
        />
      )}
    </Box>
  );
}
export default Sidebar;
