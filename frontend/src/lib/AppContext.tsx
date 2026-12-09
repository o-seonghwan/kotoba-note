import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { AppSettings, MetaOptions } from "../api/types";

/** 설정이 서버에서 오기 전까지 쓰는 기본값 (서버 기본값과 동일) */
const FALLBACK: AppSettings = {
  theme: "light", jp_font_scale: 1, show_furigana: true, word_view: "card", goal_new_words: 10,
  goal_review_words: 30, goal_listening: 10, goal_minutes: 20, store_scan_images: false,
  ai_notice_acknowledged: false, mastery_min_streak: 3, mastery_min_accuracy: 0.8,
  mastery_min_interval_days: 21, tts_rate: 1, tts_voice: "",
};

type ToastKind = "success" | "error" | "info";
interface Toast { id: number; kind: ToastKind; message: string }

interface Ctx {
  settings: AppSettings;
  updateSettings: (changes: Partial<AppSettings>) => Promise<void>;
  options: MetaOptions | null;
  aiEnabled: boolean | null;
  /** 내 Gemini Key 를 바꾼 뒤 AI 사용 가능 여부를 다시 확인 */
  refreshAi: () => void;
  toast: (message: string, kind?: ToastKind) => void;
  toasts: Toast[];
}

const AppCtx = createContext<Ctx | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<AppSettings>(() => {
    try {
      return { ...FALLBACK, ...JSON.parse(localStorage.getItem("kotoba.settings") || "{}") };
    } catch {
      return FALLBACK;
    }
  });
  const [options, setOptions] = useState<MetaOptions | null>(null);
  const [aiEnabled, setAiEnabled] = useState<boolean | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const seq = useRef(0);

  const toast = useCallback((message: string, kind: ToastKind = "success") => {
    const id = ++seq.current;
    setToasts((t) => [...t, { id, kind, message }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 5000 : 2500);
  }, []);

  useEffect(() => {
    api.settings().then(setSettings).catch(() => toast("설정을 불러오지 못해 기본값을 사용합니다.", "error"));
    api.options().then(setOptions).catch(() => undefined);
  }, [toast]);
  const refreshAi = useCallback(() => {
    api.health().then((h) => setAiEnabled(h.ai_enabled)).catch(() => setAiEnabled(false));
  }, []);
  useEffect(refreshAi, [refreshAi]);

  // 화면 설정 적용 + 오프라인 대비 로컬 사본 저장
  useEffect(() => {
    localStorage.setItem("kotoba.settings", JSON.stringify(settings));
    const root = document.documentElement;
    const dark = settings.theme === "dark" || (settings.theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
    root.classList.toggle("dark", dark);
    root.style.setProperty("--jp-scale", String(settings.jp_font_scale));
    root.classList.toggle("hide-furigana", !settings.show_furigana);
  }, [settings]);

  const updateSettings = useCallback(async (changes: Partial<AppSettings>) => {
    const prev = settings;
    setSettings((s) => ({ ...s, ...changes }));
    try {
      setSettings(await api.saveSettings(changes));
    } catch (e) {
      setSettings(prev);
      toast(e instanceof Error ? e.message : "설정을 저장하지 못했습니다.", "error");
    }
  }, [settings, toast]);

  const value = useMemo(() => ({ settings, updateSettings, options, aiEnabled, refreshAi, toast, toasts }),
    [settings, updateSettings, options, aiEnabled, refreshAi, toast, toasts]);
  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>;
}

export function useApp(): Ctx {
  const ctx = useContext(AppCtx);
  if (!ctx) throw new Error("AppProvider 밖에서 useApp을 사용했습니다.");
  return ctx;
}
