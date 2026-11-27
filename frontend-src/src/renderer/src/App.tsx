/* eslint-disable no-shadow */
import { Box, Flex, ChakraProvider, defaultSystem } from "@chakra-ui/react";
import { useState, useEffect, useRef } from "react";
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
import { CompanionPanel } from "./components/companion/companion-panel";
import { CrisisSupport } from "./components/companion/crisis-card";
import { CrisisProvider } from "./components/companion/crisis-context";

function StageModeBadge(): JSX.Element {
  const { mode, profile } = useCompanion();
  const modeMap: Record<string, { label: string; tone: string; sticker: string }> = {
    listen: {
      label: "支持性倾听 · Calm",
      tone: "先不给建议 · 专注倾听你的感受",
      sticker: "/ppt-assets/chibi-wink.png",
    },
    clarify: {
      label: "反映与澄清 · Warm",
      tone: "结合跨日记忆 · 温和梳理脉络",
      sticker: "/ppt-assets/chibi-book.png",
    },
    solve: {
      label: "共同解决问题 · Warm",
      tone: "拆解小步骤 · 自主确认下一步",
      sticker: "/ppt-assets/chibi-checklist.png",
    },
  };
  const current = (mode && modeMap[mode]) || {
    label: "六角色协同仲裁 · 自适应回应",
    tone: "State · Intent · History · Safety",
    sticker: "/ppt-assets/crystal-ball.png",
  };
  return (
    <Box
      display={{ base: "none", lg: "inline-flex" }}
      alignItems="center"
      gap="9px"
      px="14px"
      py="6px"
      bg="linear-gradient(135deg, rgba(14, 42, 82, 0.84) 0%, rgba(9, 27, 56, 0.88) 100%)"
      backdropFilter="blur(14px)"
      border="1px solid rgba(72, 224, 240, 0.48)"
      boxShadow="0 8px 24px rgba(4, 14, 32, 0.4)"
      color="#F0F8FF"
      fontSize="12.5px"
      letterSpacing="0.02em"
      userSelect="none"
      style={{
        clipPath:
          "polygon(8px 0, calc(100% - 8px) 0, 100% 8px, 100% calc(100% - 8px), calc(100% - 8px) 100%, 8px 100%, 0 calc(100% - 8px), 0 8px)",
      }}
    >
      <img
        src={current.sticker}
        alt=""
        aria-hidden="true"
        style={{ width: "22px", height: "22px", objectFit: "contain" }}
      />
      <Box as="span" fontWeight="700" color="#45F0F8">
        {current.label}
      </Box>
      <Box as="span" color="#B5D6F6" fontSize="11.5px">
        | {profile?.synthetic_demo ? "合成演示档案" : current.tone}
      </Box>
    </Box>
  );
}

function AppContent(): JSX.Element {
  const [showSidebar, setShowSidebar] = useState(() => window.innerWidth >= 768);
  const [isFooterCollapsed, setIsFooterCollapsed] = useState(false);
  const { mode } = useMode();
  const isElectron = window.api !== undefined;
  const live2dContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleResize = () => {
      const vh = window.innerHeight * 0.01;
      document.documentElement.style.setProperty("--vh", `${vh}px`);
    };
    handleResize();
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  document.documentElement.style.overflow = "hidden";
  document.body.style.overflow = "hidden";
  document.documentElement.style.height = "100%";
  document.body.style.height = "100%";
  document.documentElement.style.position = "fixed";
  document.body.style.position = "fixed";
  document.documentElement.style.width = "100%";
  document.body.style.width = "100%";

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
        <Live2D />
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

function App(): JSX.Element {
  return (
    <ChakraProvider value={defaultSystem}>
      <ModeProvider>
        <AppWithGlobalStyles />
      </ModeProvider>
    </ChakraProvider>
  );
}

function AppWithGlobalStyles(): JSX.Element {
  return (
    <>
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
                                    <AppContent />
                                    <CompanionPanel />
                                    <CrisisSupport />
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
    </>
  );
}

export default App;
