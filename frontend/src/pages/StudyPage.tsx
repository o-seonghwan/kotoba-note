import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { AlertTriangle, BookOpenText, CalendarClock, ChevronRight, ClipboardCheck, GitCompareArrows, Layers, ListChecks, NotebookPen, PlayCircle, Repeat2, Sparkles, Target } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { QuizSessionBrief, StudySummary } from "../api/types";
import { TopBar } from "../components/AppShell";
import { StudySetup, type Preset } from "../components/StudySetup";
import { Card, ErrorBox, Sheet, Spinner } from "../components/ui";
import { useApp } from "../lib/AppContext";
import { loadFlash, pickDirection, saveFlash } from "../lib/study";
import { speechSupported } from "../lib/speech";

/** 학습 센터 — 오늘의 복습·새 단어·취약 단어 바로 시작, 이어하기, 직접 설정. */
export default function StudyPage() {
  const nav = useNavigate();
  const location = useLocation();
  const { toast } = useApp();
  const [summary, setSummary] = useState<StudySummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [unfinished, setUnfinished] = useState<QuizSessionBrief[]>([]);
  const [preset, setPreset] = useState<Preset | null>((location.state as { preset?: Preset } | null)?.preset ?? null);
  const [busy, setBusy] = useState<string | null>(null);
  const flash = loadFlash();

  const load = () => {
    setError(null);
    api.studySummary().then(setSummary).catch((e) => setError(e instanceof ApiError ? e.message : "학습 정보를 불러오지 못했습니다."));
    api.quizSessions(true).then(setUnfinished).catch(() => undefined);
  };
  useEffect(load, []);
  useEffect(() => {
    if (location.state) nav(location.pathname, { replace: true, state: null }); // 새로고침 시 시트가 다시 열리지 않도록
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const quickFlash = async (key: string, mode: "mixed" | "due" | "new" | "weak", limit: number, label: string) => {
    setBusy(key);
    try {
      const { cards } = await api.studyQueue({ mode, limit, shuffle: mode !== "due" });
      if (!cards.length) {
        toast(mode === "due" ? "지금 복습할 단어가 없습니다." : "학습할 단어가 없습니다.", "info");
        return;
      }
      saveFlash({ cards, dirs: cards.map((c) => pickDirection(c, ["jp_ko"], speechSupported())), index: 0, directions: ["jp_ko"],
        counts: { 1: 0, 2: 0, 3: 0, 4: 0 }, requeued: {}, label, startedAt: new Date().toISOString() });
      nav("/study/flashcards");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "학습을 시작하지 못했습니다.", "error");
    } finally {
      setBusy(null);
    }
  };

  if (error) return <div><TopBar title="학습" /><ErrorBox message={error} onRetry={load} /></div>;
  if (!summary) return <div><TopBar title="학습" /><Spinner /></div>;

  const t = summary.today;
  const g = summary.goals;
  const todayLimit = Math.max(g.goal_review_words + g.goal_new_words, 10);

  return (
    <div>
      <TopBar title="학습" />
      <div className="p-4 space-y-4">
        <div className="grid grid-cols-3 gap-2">
          <Stat label="지금 복습" value={summary.due_now} accent />
          <Stat label="새 단어" value={summary.new_available} />
          <Stat label="오늘 학습" value={t.new_words + t.reviewed_words} />
        </div>

        {(flash || unfinished.length > 0) && (
          <section aria-label="이어하기" className="space-y-2">
            {flash && (
              <Card className="p-3 flex items-center gap-3">
                <PlayCircle className="size-6 text-leaf-500 shrink-0" aria-hidden />
                <div className="flex-1 min-w-0">
                  <p className="font-medium">플래시카드 이어하기</p>
                  <p className="text-xs text-muted truncate">{flash.label} · {flash.index}/{flash.cards.length}장</p>
                </div>
                <button className="text-sm text-muted px-2 h-9" onClick={() => { saveFlash(null); load(); }}>그만두기</button>
                <Link to="/study/flashcards" className="text-sm font-medium text-leaf-600 px-2 h-9 inline-flex items-center">계속</Link>
              </Card>
            )}
            {unfinished.slice(0, 2).map((q) => (
              <Card key={q.id} className="p-3 flex items-center gap-3">
                <ListChecks className="size-6 text-leaf-500 shrink-0" aria-hidden />
                <div className="flex-1"><p className="font-medium">퀴즈 이어하기</p><p className="text-xs text-muted">{q.answered}/{q.total}문제 · 정답 {q.correct ?? 0}</p></div>
                <Link to={`/study/quiz?session=${q.id}`} className="text-sm font-medium text-leaf-600 px-2 h-9 inline-flex items-center">계속</Link>
              </Card>
            ))}
          </section>
        )}

        <section className="space-y-2" aria-label="바로 시작">
          <BigAction icon={<CalendarClock className="size-6" />} title="오늘의 학습"
            desc={`복습 예정 ${summary.due_now}개를 먼저, 이어서 새 단어 (최대 ${todayLimit}장)`}
            loading={busy === "today"} onClick={() => quickFlash("today", "mixed", todayLimit, "오늘의 학습")} primary />
          <div className="grid grid-cols-2 gap-2">
            <SmallAction icon={<Sparkles className="size-5" />} title="새 단어"
              desc={summary.new_available ? `${Math.min(Math.max(g.goal_new_words, 1), summary.new_available)}개 (남은 새 단어 ${summary.new_available})` : "남은 새 단어 없음"}
              disabled={!summary.new_available} loading={busy === "new"} onClick={() => quickFlash("new", "new", Math.max(g.goal_new_words, 1), "새 단어")} />
            <SmallAction icon={<AlertTriangle className="size-5" />} title="취약 단어" desc={`${summary.weak_count}개`}
              disabled={!summary.weak_count} loading={busy === "weak"} onClick={() => quickFlash("weak", "weak", 50, "취약 단어")} />
          </div>
        </section>

        <section className="space-y-2" aria-label="직접 설정">
          <h2 className="font-bold">직접 설정해서 학습</h2>
          <div className="grid grid-cols-2 gap-2">
            <SmallAction icon={<Layers className="size-5" />} title="플래시카드" desc="방향·범위 선택" onClick={() => setPreset({ kind: "flashcard" })} />
            <SmallAction icon={<ListChecks className="size-5" />} title="퀴즈" desc="객관식·주관식·듣기" onClick={() => setPreset({ kind: "quiz" })} />
          </div>
        </section>

        <section className="space-y-2" aria-label="심화 학습">
          <h2 className="font-bold">심화 학습</h2>
          <div className="grid grid-cols-2 gap-2">
            <NavTile to="/conjugation" icon={<Repeat2 className="size-5" />} title="활용 학습" desc="동사·형용사 활용표·퀴즈" />
            <NavTile to="/exam" icon={<ClipboardCheck className="size-5" />} title="시험 모드" desc="제한 시간·결과 분석" />
            <NavTile to="/reading" icon={<BookOpenText className="size-5" />} title="AI 독해" desc="내 단어로 만든 지문" />
            <NavTile to="/compare" icon={<GitCompareArrows className="size-5" />} title="단어 비교" desc="비슷한 단어의 차이" />
          </div>
        </section>

        <section className="space-y-2" aria-label="관리">
          <NavRow to="/review" icon={<CalendarClock className="size-5" />} title="복습 센터" desc={`오늘 남은 복습 ${summary.due_today}개 · 다음 7일 일정`} />
          <NavRow to="/mistakes" icon={<NotebookPen className="size-5" />} title="오답 노트" desc={`틀린 단어 ${summary.mistake_words}개`} />
          <NavRow to="/settings" icon={<Target className="size-5" />} title="학습 목표·암기 완료 기준" desc={`새 단어 ${g.goal_new_words} · 복습 ${g.goal_review_words} · 듣기 ${g.goal_listening}`} />
        </section>
      </div>

      <Sheet open={!!preset} onClose={() => setPreset(null)} title="학습 설정">
        {preset && <StudySetup preset={preset} onStarted={() => setPreset(null)} />}
      </Sheet>
    </div>
  );
}

function Stat({ label, value, accent }: { label: string; value: number; accent?: boolean }) {
  return (
    <Card className="p-3 text-center">
      <p className="text-xs text-muted">{label}</p>
      <p className={`text-2xl font-bold mt-0.5 tabular-nums ${accent && value > 0 ? "text-leaf-600" : ""}`}>{value.toLocaleString()}</p>
    </Card>
  );
}

function BigAction({ icon, title, desc, onClick, loading, primary }: { icon: React.ReactNode; title: string; desc: string; onClick: () => void; loading?: boolean; primary?: boolean }) {
  return (
    <button type="button" onClick={onClick} disabled={loading}
      className={`w-full text-left rounded-2xl p-4 flex items-center gap-3 disabled:opacity-60 ${primary ? "bg-leaf-500 text-white dark:text-paper" : "bg-card border border-line"}`}>
      <span className="shrink-0" aria-hidden>{icon}</span>
      <span className="flex-1"><span className="block font-bold">{loading ? "준비 중…" : title}</span><span className="block text-sm opacity-85">{desc}</span></span>
      <ChevronRight className="size-5 opacity-80" aria-hidden />
    </button>
  );
}

function SmallAction({ icon, title, desc, onClick, loading, disabled }: { icon: React.ReactNode; title: string; desc: string; onClick: () => void; loading?: boolean; disabled?: boolean }) {
  return (
    <button type="button" onClick={onClick} disabled={loading || disabled}
      className="text-left rounded-2xl p-3 bg-card border border-line hover:bg-leaf-50 disabled:opacity-50 disabled:hover:bg-card">
      <span className="text-leaf-600" aria-hidden>{icon}</span>
      <span className="block font-bold mt-1">{loading ? "준비 중…" : title}</span>
      <span className="block text-xs text-muted">{desc}</span>
    </button>
  );
}

function NavTile({ to, icon, title, desc }: { to: string; icon: React.ReactNode; title: string; desc: string }) {
  return (
    <Link to={to} className="text-left rounded-2xl p-3 bg-card border border-line hover:bg-leaf-50">
      <span className="text-leaf-600" aria-hidden>{icon}</span>
      <span className="block font-bold mt-1">{title}</span>
      <span className="block text-xs text-muted">{desc}</span>
    </Link>
  );
}

function NavRow({ to, icon, title, desc }: { to: string; icon: React.ReactNode; title: string; desc: string }) {
  return (
    <Link to={to}>
      <Card className="p-3 flex items-center gap-3 hover:bg-leaf-50">
        <span className="size-10 rounded-xl bg-leaf-50 text-leaf-600 flex items-center justify-center" aria-hidden>{icon}</span>
        <span className="flex-1"><span className="block font-medium">{title}</span><span className="block text-xs text-muted">{desc}</span></span>
        <ChevronRight className="size-5 text-muted" aria-hidden />
      </Card>
    </Link>
  );
}
