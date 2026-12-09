import type { ReactNode } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft, BookText, Ellipsis, GraduationCap, Home, PlusCircle } from "lucide-react";
import { CheckCircle2, AlertTriangle, Info } from "lucide-react";
import { useApp } from "../lib/AppContext";
import { IconButton } from "./ui";

/**
 * 모바일 기준 레이아웃 — 데스크톱에서도 가운데 480px 폭의 모바일 화면을 쓴다.
 * 하단 탭: 홈·단어장·수집·학습·더보기(통계·데이터 관리·설정 등).
 */
const TABS = [
  { to: "/", label: "홈", Icon: Home, end: true },
  { to: "/words", label: "단어장", Icon: BookText },
  { to: "/collect", label: "수집", Icon: PlusCircle },
  { to: "/study", label: "학습", Icon: GraduationCap, also: ["/review", "/mistakes", "/conjugation", "/exam", "/reading", "/compare"] },
  { to: "/more", label: "더보기", Icon: Ellipsis, also: ["/settings", "/stats", "/data"] },
];

export function AppShell() {
  const { toasts } = useApp();
  const { pathname } = useLocation();
  return (
    <div className="min-h-full bg-[#ece7db] dark:bg-[#111310]">
      <div className="relative mx-auto max-w-[480px] min-h-dvh bg-paper flex flex-col shadow-[0_0_0_1px_var(--color-line)]">
        <main className="flex-1 pb-[calc(72px+env(safe-area-inset-bottom))]">
          <Outlet />
        </main>
        <nav aria-label="주요 메뉴"
          className="fixed bottom-0 left-1/2 -translate-x-1/2 w-full max-w-[480px] z-40 bg-card/95 backdrop-blur border-t border-line pb-safe">
          <ul className="grid grid-cols-5 h-16">
            {TABS.map(({ to, label, Icon, end, also }) => (
              <li key={to}>
                <NavLink to={to} end={end}
                  className={({ isActive }) => `h-full flex flex-col items-center justify-center gap-0.5 text-[11px] ${isActive || also?.some((p) => pathname.startsWith(p)) ? "text-leaf-600 font-semibold" : "text-muted"}`}>
                  <Icon className="size-[22px]" aria-hidden />{label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="fixed top-3 left-1/2 -translate-x-1/2 w-full max-w-[480px] px-4 z-[70] flex flex-col gap-2 pointer-events-none" aria-live="polite">
          {toasts.map((t) => (
            <div key={t.id} role={t.kind === "error" ? "alert" : "status"}
              className={`pointer-events-auto flex items-start gap-2 rounded-xl px-4 py-3 text-sm shadow-lg text-white ${t.kind === "error" ? "bg-berry" : t.kind === "info" ? "bg-sky" : "bg-leaf-600 dark:text-paper"}`}>
              {t.kind === "error" ? <AlertTriangle className="size-4 mt-0.5 shrink-0" /> : t.kind === "info" ? <Info className="size-4 mt-0.5 shrink-0" /> : <CheckCircle2 className="size-4 mt-0.5 shrink-0" />}
              <span>{t.message}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/** 화면 상단 바 */
export function TopBar({ title, back, actions }: { title: ReactNode; back?: boolean | string; actions?: ReactNode }) {
  const nav = useNavigate();
  return (
    <header className="sticky top-0 z-30 bg-paper/95 backdrop-blur flex items-center gap-1 h-14 px-2 border-b border-line/60">
      {back ? (
        <IconButton label="뒤로" onClick={() => (typeof back === "string" ? nav(back) : nav(-1))}><ArrowLeft className="size-5" /></IconButton>
      ) : <span className="w-2" />}
      <h1 className="flex-1 text-lg font-bold truncate">{title}</h1>
      <div className="flex items-center">{actions}</div>
    </header>
  );
}
