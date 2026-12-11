/* eslint-disable no-shadow */
import { Box, Flex, ChakraProvider, defaultSystem } from "@chakra-ui/react";
import { useState, useEffect, useRef } from "react";
import "./i18n";
import Sidebar from "./components/sidebar/sidebar";
import Footer from "./components/footer/footer";
import { AiStateProvider } from "./context/ai-state-context";
import { Live2DConfigProvider } from "./context/live2d-config-context";
import { SubtitleProvider } from "./context/subtitle-context";
import { BgUrlProvider } from "./context/bgurl-context";
import { layoutStyles } from "./layout";
import WebSocketHandler from "./services/websocket-handler";
import { CameraProvider } from "./context/camera-context";
import { ChatHistoryProvider } from "./context/chat-history-context";
import { CharacterConfigProvider } from "./context/character-config-context";
import { Toaster } from "./components/ui/toaster";
import { VADProvider } from "./context/vad-context";
import { Live2D } from "./components/canvas/live2d";
import TitleBar from "./components/electron/title-bar";
import { InputSubtitle } from "./components/electron/input-subtitle";
import { ProactiveSpeakProvider } from "./context/proactive-speak-context";
import { ScreenCaptureProvider } from "./context/screen-capture-context";
import { GroupProvider } from "./context/group-context";
import { BrowserProvider } from "./context/browser-context";
// eslint-disable-next-line import/no-extraneous-dependencies, import/newline-after-import
import "@chatscope/chat-ui-kit-styles/dist/default/styles.min.css";
import Background from "./components/canvas/background";
import WebSocketStatus from "./components/canvas/ws-status";
import Subtitle from "./components/canvas/subtitle";
import { ModeProvider, useMode } from "./context/mode-context";
import { CompanionProvider, useCompanion } from "./components/companion/companion-context";
import { VoiceSettings } from "./components/companion/voice-settings";
import { CrisisSupport } from "./components/companion/crisis-card";
import { CloudConsentOnboarding } from "./components/companion/cloud-consent";
import { CrisisProvider } from "./components/companion/crisis-context";
import { useRouter } from "./router";
import { AppNavRail } from "./components/layout/AppNavRail";
import { InsightsPage } from "./pages/InsightsPage";
import { JourneyPage } from "./pages/JourneyPage";
import { ReplayPage } from "./pages/ReplayPage";
import { SettingsPage } from "./pages/SettingsPage";
import { LAppAdapter } from "../WebSDK/src/lappadapter";

let live2dCorePromise: Promise<boolean> | null = null;

function ensureLive2DCore(): Promise<boolean> {
  if (typeof window === "undefined") return Promise.resolve(false);
  (window as any).getLAppAdapter = () => LAppAdapter.getInstance();
  if ((window as any).Live2DCubismCore) return Promise.resolve(true);
  if (live2dCorePromise) return live2dCorePromise;

  live2dCorePromise = new Promise<boolean>((resolve) => {
    const existing = document.querySelector<HTMLScriptElement>(
      'script[data-live2d-core="true"]',
    );
    if (existing) {
      existing.addEventListener("load", () => resolve(true), { once: true });
      existing.addEventListener("error", () => resolve(false), { once: true });
      return;
    }
    const script = document.createElement("script");
    script.dataset.live2dCore = "true";
    script.src = `${import.meta.env.BASE_URL}libs/live2dcubismcore.js`;
    script.async = true;
    script.onload = () => {
      console.log("Live2D Cubism Core loaded successfully.");
      resolve(true);
    };
    script.onerror = (error) => {
      console.error("Failed to load Live2D Cubism Core:", error);
      live2dCorePromise = null;
      resolve(false);
    };
    document.head.appendChild(script);
  });
  return live2dCorePromise;
}

function StageModeBadge(): JSX.Element {
  const { mode, profile } = useCompanion();
  const modeMap: Record<string, { label: string; sticker: string }> = {
    listen: {
      label: "支持性倾听",
      sticker: "/ppt-assets/chibi-wink.png",
    },
    clarify: {
      label: "反映与澄清",
      sticker: "/ppt-assets/chibi-book.png",
    },
    solve: {
      label: "共同解决问题",
      sticker: "/ppt-assets/chibi-checklist.png",
    },
  };
  const current = (mode && modeMap[mode]) || {
    label: "六角色协同 · 自适应",
    sticker: "/ppt-assets/crystal-ball.png",
  };
  return (
    <Box
      display={{ base: "none", lg: "inline-flex" }}
      alignItems="center"
      gap="9px"
      px="14px"
      py="6px"
      bg="var(--xp-stage-pill-bg)"
      backdropFilter="blur(14px)"
      border="1px solid var(--xp-stage-pill-line)"
      borderRadius="999px"
      boxShadow="var(--xp-stage-pill-shadow)"
      color="var(--xp-text)"
      fontSize="12.5px"
      letterSpacing="0.02em"
      userSelect="none"
    >
      <img
        src={current.sticker}
        alt=""
        aria-hidden="true"
        style={{ width: "22px", height: "22px", objectFit: "contain" }}
      />
      <Box as="span" fontWeight="700" color="var(--xp-accent)">
        {current.label}
      </Box>
      {profile?.synthetic_demo && (
        <Box as="span" color="var(--xp-soft)" fontSize="11.5px">
          | 合成演示档案
        </Box>
      )}
    </Box>
  );
}

function AppContent(): JSX.Element {
  const [showSidebar, setShowSidebar] = useState(() => window.innerWidth >= 768);
  const [isFooterCollapsed, setIsFooterCollapsed] = useState(false);
  const [live2dReady, setLive2dReady] = useState(
    () => typeof window !== "undefined" && Boolean((window as any).Live2DCubismCore),
  );
  const { mode } = useMode();
  const isElectron = window.api !== undefined;
  const live2dContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    void ensureLive2DCore().then((ok) => {
      if (active && ok) setLive2dReady(true);
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const handleResize = () => {
      const vh = window.innerHeight * 0.01;
      document.documentElement.style.setProperty("--vh", `${vh}px`);
    };
    handleResize();
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  useEffect(() => {
    document.documentElement.style.overflow = "hidden";
    document.body.style.overflow = "hidden";
    document.documentElement.style.height = "100%";
    document.body.style.height = "100%";
    document.documentElement.style.position = "fixed";
    document.body.style.position = "fixed";
    document.documentElement.style.width = "100%";
    document.body.style.width = "100%";
  }, []);

  const live2dBaseStyle = {
    position: "absolute" as const,
    overflow: "hidden",
    transition: "all 0.3s ease-in-out",
    pointerEvents: "auto" as const,
  };

  const getResponsiveLive2DWindowStyle = (sidebarVisible: boolean) => ({
    ...live2dBaseStyle,
    top: isElectron ? "30px" : "0px",
    height: `calc(100% - ${isElectron ? "30px" : "0px"})`,
    zIndex: 5,
    left: {
      base: "0px",
      md: sidebarVisible ? "450px" : "24px",
    },
    width: {
      base: "100%",
      md: `calc(100% - ${sidebarVisible ? "450px" : "24px"})`,
    },
  });

  const live2dPetStyle = {
    ...live2dBaseStyle,
    top: 0,
    left: 0,
    width: "100vw",
    height: "100vh",
    zIndex: 15,
  };

  return (
    <>
      <Box
        ref={live2dContainerRef}
        {...(mode === "window"
          ? getResponsiveLive2DWindowStyle(showSidebar)
          : live2dPetStyle)}
      >
        {live2dReady && <Live2D />}
      </Box>

      {mode === "window" && (
        <>
          {isElectron && <TitleBar />}
          <Flex {...layoutStyles.appContainer}>
            <Box
              {...layoutStyles.sidebar}
              {...(!showSidebar && { width: "24px" })}
            >
              <Sidebar
                isCollapsed={!showSidebar}
                onToggle={() => setShowSidebar(!showSidebar)}
              />
            </Box>
            <Box {...layoutStyles.mainContent}>
              <Background />
              <Box
                position="absolute"
                top="18px"
                left="22px"
                right="22px"
                zIndex={10}
                display="flex"
                alignItems="center"
                justifyContent="space-between"
                pointerEvents="none"
              >
                <Box pointerEvents="auto">
                  <WebSocketStatus />
                </Box>
                <Box pointerEvents="auto">
                  <StageModeBadge />
                </Box>
              </Box>
              <Box
                position="absolute"
                bottom={isFooterCollapsed ? "38px" : "174px"}
                left="50%"
                transform="translateX(-50%)"
                zIndex={10}
                width={{ base: "88%", md: "68%" }}
              >
                <Subtitle />
              </Box>
              <Box
                {...layoutStyles.footer}
                zIndex={10}
                {...(isFooterCollapsed && layoutStyles.collapsedFooter)}
              >
                <Footer
                  isCollapsed={isFooterCollapsed}
                  onToggle={() => setIsFooterCollapsed(!isFooterCollapsed)}
                />
              </Box>
            </Box>
          </Flex>
        </>
      )}

      {mode === "pet" && <InputSubtitle />}
    </>
  );
}

function AuthenticatedWorkspace(): JSX.Element {
  const { actions } = useCompanion();
  const { path } = useRouter();

  return (
    <div className="xp-root">
      <AppNavRail pending={actions.filter((action) => action.status === "pending").length} />
      <div className="xp-stage" data-hidden={path !== "/chat"}>
        <AppContent />
      </div>
      {path !== "/chat" && (
        <div className="xp-pages">
          {path === "/insights" && <InsightsPage />}
          {path === "/journey" && <JourneyPage />}
          {path === "/replay" && <ReplayPage />}
          {path === "/settings" && <SettingsPage />}
        </div>
      )}
      <VoiceSettings />
      <CloudConsentOnboarding />
      <CrisisSupport />
    </div>
  );
}

export default function WorkspaceApp(): JSX.Element {
  return (
    <ChakraProvider value={defaultSystem}>
      <ModeProvider>
        <CameraProvider>
          <ScreenCaptureProvider>
            <CharacterConfigProvider>
              <ChatHistoryProvider>
                <AiStateProvider>
                  <ProactiveSpeakProvider>
                    <Live2DConfigProvider>
                      <SubtitleProvider>
                        <VADProvider>
                          <BgUrlProvider>
                            <GroupProvider>
                              <BrowserProvider>
                                <CrisisProvider>
                                  <WebSocketHandler>
                                    <Toaster />
                                    <CompanionProvider>
                                      <AuthenticatedWorkspace />
                                    </CompanionProvider>
                                  </WebSocketHandler>
                                </CrisisProvider>
                              </BrowserProvider>
                            </GroupProvider>
                          </BgUrlProvider>
                        </VADProvider>
                      </SubtitleProvider>
                    </Live2DConfigProvider>
                  </ProactiveSpeakProvider>
                </AiStateProvider>
              </ChatHistoryProvider>
            </CharacterConfigProvider>
          </ScreenCaptureProvider>
        </CameraProvider>
      </ModeProvider>
    </ChakraProvider>
  );
}
