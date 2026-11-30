import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { useWebSocket } from "@/context/websocket-context";
import { useChatHistory } from "@/context/chat-history-context";
import { wsService } from "@/services/websocket-service";
import type {
  ActionItem,
  EpisodeItem,
  Mode,
  PersonalExperience,
  Profile,
  StateRecord,
  Trend,
  Turn,
  VoiceStatus,
} from "./types";
import "./companion.css";
import { toaster } from "@/components/ui/toaster";
import { useCrisis } from "./crisis-context";
import type { CrisisNotice } from "@/utils/crisis-support";
import { downloadCompanionExport } from "@/utils/companion-export";
import { useAuth } from "@/context/auth-context";
import { useRouter } from "@/router";
import type { RoutePath } from "@/router";

type Tab = "overview" | "trend" | "records" | "actions" | "replay" | "trial";
interface CompanionContextValue {
  crisis: CrisisNotice | null;
  acknowledgeCrisis: () => void;
  profile: Profile | null;
  records: StateRecord[];
  trend: Trend | null;
  review: string[];
  turns: Turn[];
  actions: ActionItem[];
  experiences: PersonalExperience[];
  episodes: EpisodeItem[];
  mode: Mode;
  tab: Tab;
  open: boolean;
  demoView: boolean;
  busy: boolean;
  error: string;
  loading: boolean;
  connected: boolean;
  show: (tab?: Tab) => void;
  close: () => void;
  setTab: (tab: Tab) => void;
  refresh: () => Promise<void>;
  selectMode: (mode: Mode) => void;
  mutate: (path: string, method: string, body?: unknown) => Promise<boolean>;
  exportData: () => Promise<boolean>;
  voice: VoiceStatus | null;
  voiceOpen: boolean;
  showVoice: () => void;
  closeVoice: () => void;
}
const Context = createContext<CompanionContextValue | null>(null);
export function useCompanion() {
  const value = useContext(Context);
  if (!value) throw new Error("CompanionProvider missing");
  return value;
}
export function CompanionProvider({ children }: { children: React.ReactNode }) {
  const { baseUrl, sendMessage } = useWebSocket();
  const { currentHistoryUid } = useChatHistory();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const { crisis, dismiss } = useCrisis();
  const auth = useAuth();
  const { navigate } = useRouter();
  const authenticated = auth.authenticated;
  const refreshAuth = auth.refreshAuth;
  const [records, setRecords] = useState<StateRecord[]>([]);
  const [trend, setTrend] = useState<Trend | null>(null);
  const [review, setReview] = useState<string[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [actions, setActions] = useState<ActionItem[]>([]);
  const [experiences, setExperiences] = useState<PersonalExperience[]>([]);
  const [episodes, setEpisodes] = useState<EpisodeItem[]>([]);
  const [mode, setMode] = useState<Mode>(null);
  const [demoView] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "demo",
  );
  const [tab, setTab] = useState<Tab>(demoView ? "replay" : "overview");
  const [open, setOpen] = useState(demoView);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [connected, setConnected] = useState(
    wsService.getCurrentState() === "OPEN",
  );
  const generation = useRef(0);
  const introducedProfile = useRef<string | null>(null);
  const historyRef = useRef(currentHistoryUid);
  historyRef.current = currentHistoryUid;
  const api = useCallback(
    async <T,>(path: string, method = "GET", body?: unknown): Promise<T> => {
      const response = await fetch(`${baseUrl}/api/companion${path}`, {
        method,
        credentials: "include",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      if (response.status === 401) void refreshAuth();
      if (!response.ok) {
        const detail = await response.json().catch(() => null);
        throw new Error(
          typeof detail?.detail === "string"
            ? detail.detail
            : "操作未完成，请检查输入或服务连接。",
        );
      }
      return response.json();
    },
    [baseUrl, refreshAuth],
  );
  const refresh = useCallback(async () => {
    const revision = ++generation.current;
    if (!authenticated) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [p, r, t, ts, a, e, eps, v] = await Promise.all([
        api<Profile>("/profile"),
        api<StateRecord[]>("/states"),
        api<{ trend: Trend; review: string[] }>("/trend"),
        api<Turn[]>("/turns"),
        api<ActionItem[]>("/actions"),
        api<PersonalExperience[]>("/experiences"),
        api<EpisodeItem[]>("/episodes").catch(() => []),
        api<VoiceStatus>("/voice").catch(() => null),
      ]);
      if (revision !== generation.current) return;
      setProfile(p);
      setVoice(v);
      setRecords(r);
      setTrend(t.trend);
      setReview(t.review);
      setTurns(ts);
      setActions(a);
      setExperiences(e);
      setEpisodes(eps);
      setError("");
    } catch (e) {
      if (revision === generation.current)
        setError(e instanceof Error ? e.message : "连接失败");
    } finally {
      if (revision === generation.current) setLoading(false);
    }
  }, [api, authenticated]);
  useEffect(() => {
    setProfile(null);
    setVoice(null);
    setVoiceOpen(false);
    setRecords([]);
    setTurns([]);
    setActions([]);
    setExperiences([]);
    setTrend(null);
    void refresh();
    return () => {
      generation.current += 1;
    };
  }, [refresh]);
  useEffect(() => {
    setMode(null);
  }, [currentHistoryUid]);
  useEffect(() => {
    if (
      !demoView &&
      profile?.trial_mode &&
      !profile.consent?.accepted &&
      introducedProfile.current !== profile.label
    ) {
      introducedProfile.current = profile.label;
      setTab("trial");
      setOpen(true);
    }
  }, [profile, demoView]);
  useEffect(() => {
    if (
      !demoView &&
      profile &&
      voice?.available &&
      !voice.preference &&
      !(auth.multiUser && profile.cloud_fallback_available && profile.consent === null) &&
      (!profile.trial_mode || profile.consent?.accepted)
    ) {
      setVoiceOpen(true);
    }
  }, [profile, voice, demoView, auth.multiUser]);
  useEffect(() => {
    const messages = wsService.onMessage((message) => {
      if (
        message.type === "companion-mode" &&
        message.history_uid === historyRef.current
      )
        setMode(message.mode ?? null);
      if (message.type === "companion-turn" && message.turn) {
        const turn = message.turn;
        setTurns((prev) => [turn, ...prev.filter((t) => t.id !== turn.id)]);
        if (turn.scope.endsWith(`:${historyRef.current}`))
          setMode(turn.support_mode);
      }
      if (
        [
          "companion-refresh",
          "new-history-created",
          "history-data",
          "config-switched",
        ].includes(message.type)
      ) {
        if (message.type !== "companion-refresh") setMode(null);
        void refresh();
      }
    });
    const connection = wsService.onStateChange((state) => {
      setConnected(state === "OPEN");
      if (state === "OPEN") void refresh();
      else {
        setMode(null);
        generation.current += 1;
        setProfile(null);
        setVoice(null);
        setVoiceOpen(false);
        setTurns([]);
        setRecords([]);
        setTrend(null);
        setActions([]);
        setExperiences([]);
        setEpisodes([]);
      }
    });
    return () => {
      messages.unsubscribe();
      connection.unsubscribe();
    };
  }, [refresh]);
  const mutate = useCallback(
    async (path: string, method: string, body?: unknown) => {
      setBusy(true);
      setError("");
      try {
        await api(path, method, body);
        await refresh();
        return true;
      } catch (e) {
        const message = e instanceof Error ? e.message : "操作失败";
        setError(message);
        toaster.create({ title: message, type: "error", duration: 5000 });
        return false;
      } finally {
        setBusy(false);
      }
    },
    [api, refresh],
  );
  const exportData = useCallback(async () => {
    setBusy(true);
    setError("");
    try {
      await downloadCompanionExport(baseUrl);
      return true;
    } catch (e) {
      const message =
        e instanceof Error ? e.message : "导出未完成，请稍后重试。";
      setError(message);
      toaster.create({ title: message, type: "error", duration: 5000 });
      return false;
    } finally {
      setBusy(false);
    }
  }, [baseUrl]);
  const selectMode = (next: Mode) =>
    sendMessage({
      type: "companion-mode",
      mode: next,
      history_uid: currentHistoryUid,
    });
  const acknowledgeCrisis = () => {
    const notice = crisis;
    if (!notice) return;
    // This is a UI acknowledgement, never a change to the Safety risk state.
    dismiss(notice);
    void api("/events", "POST", { name: "crisis_ack" }).catch(() => {
      toaster.create({
        title: "已关闭安全提示，但确认记录未保存。",
        type: "error",
        duration: 5000,
      });
    });
  };
  const pageFor: Record<Tab, RoutePath> = {
    overview: "/insights",
    trend: "/insights",
    records: "/insights",
    actions: "/journey",
    replay: "/replay",
    trial: "/settings",
  };
  // Former dialog entry points now open the matching full page.
  const show = (next: Tab = "overview") => {
    const target =
      profile?.trial_mode && !profile.consent?.accepted && next !== "replay"
        ? "trial"
        : next;
    setTab(target);
    navigate(pageFor[target]);
    void refresh();
  };
  return (
    <Context.Provider
      value={{
        crisis,
        acknowledgeCrisis,
        profile,
        records,
        trend,
        review,
        turns,
        actions,
        experiences,
        episodes,
        mode,
        tab,
        open,
        demoView,
        busy,
        error,
        loading,
        connected,
        show,
        close: () => setOpen(false),
        setTab,
        refresh,
        selectMode,
        mutate,
        exportData,
        voice,
        voiceOpen,
        showVoice: () => setVoiceOpen(true),
        closeVoice: () => setVoiceOpen(false),
      }}
    >
      {children}
    </Context.Provider>
  );
}
