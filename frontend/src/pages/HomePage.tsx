import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertTriangle, BookText, CalendarClock, ChevronRight, Flame, Music, Pencil, Play, Plus, Sparkles, Target } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { Dashboard, WordBrief } from "../api/types";
import { Button, Card, ErrorBox, Spinner } from "../components/ui";
import { ProgressBar } from "../components/song-bits";
import { Furigana, StatusBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { useAuth } from "../lib/auth";
import { speechSupported } from "../lib/speech";
import { pickDirection, saveFlash } from "../lib/study";

/**
 * 홈 대시보드 — 실제 학습 기록으로만 계산한 오늘의 목표·달성률·연속 학습일·학습 계획(복습 우선)·추천 단어 등.
 */
export default function HomePage() {
  const { aiEnabled, toast } = useApp();
  const { authRequired } = useAuth();
  const nav = useNavigate();
  const [d, setD] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => {
    setError(null);
    api.dashboard().then(setD).catch((e) => setError(e instanceof ApiError ? e.message : "홈 정보를 불러오지 못했습니다."));
  };
  useEffect(load, []);

  const start = async () => {
    if (!d) return;
    if (!d.plan.total) { nav("/study"); return; }
    setBusy(true);
    try {
      // 복습 예정 단어가 먼저 오도록 섞지 않는다
      const { cards } = await api.studyQueue({ mode: "mixed", limit: d.plan.total, shuffle: false });
      if (!cards.length) { toast("지금 학습할 단어가 없습니다.", "info"); return; }
      saveFlash({ cards, dirs: cards.map((c) => pickDirection(c, ["jp_ko"], speechSupported())), index: 0, directions: ["jp_ko"],
        counts: { 1: 0, 2: 0, 3: 0, 4: 0 }, requeued: {}, label: "오늘의 학습", startedAt: new Date().toISOString() });
      nav("/study/flashcards");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "학습을 시작하지 못했습니다.", "error");
    } finally { setBusy(false); }
  };

  return (
    <div className="p-4 space-y-4">
      <header className="pt-4 pb-1 flex items-end gap-2">
        <div className="flex-1">
          <p className="text-sm text-muted">오늘도 한 단어씩</p>
          <h1 className="text-2xl font-bold">코토바 노트 <span className="jp text-leaf-500 whitespace-nowrap">言葉ノート</span></h1>
        </div>
        {d && (
          <Link to="/stats" className="h-9 px-3 rounded-full border border-line bg-card text-sm inline-flex items-center gap-1"
            aria-label={`연속 학습 ${d.streak.current}일, 통계 보기`}>
            <Flame className={`size-4 ${d.streak.current ? "text-sun" : "text-muted"}`} aria-hidden />
            연속 {d.streak.current}일
          </Link>
        )}
      </header>

      {error && <ErrorBox message={error} onRetry={load} />}
      {!d && !error && <Spinner />}

      {d && (
        <>
          <div className="grid grid-cols-4 gap-2">
            <Stat label="전체 단어" value={d.total_words} />
            <Stat label="미학습" value={d.unlearned_words} hint={d.added_today ? `오늘 +${d.added_today}` : undefined} />
            <Stat label="오늘 복습" value={d.due_today} />
            <Stat label="암기 완료" value={d.mastered_words} />
          </div>

          {d.total_words === 0 ? (
            <Card className="p-6 text-center text-sm text-muted">
              <BookText className="size-6 mx-auto mb-2 text-leaf-500" aria-hidden />
              아직 단어가 없습니다. 단어를 모으면 오늘의 학습 계획이 만들어져요.
              <div className="mt-3 flex justify-center gap-2">
                <Link to="/words/new"><Button variant="secondary"><Plus className="size-4" />직접 추가</Button></Link>
                <Link to="/collect"><Button variant="secondary">수집하기</Button></Link>
              </div>
            </Card>
          ) : (
            <TodayCard d={d} busy={busy} onStart={start} />
          )}

          {d.recommended.length > 0 && (
            <Section title="오늘의 추천 단어" more={{ to: "/review", label: "복습 센터" }}>
              <ul className="space-y-2">
                {d.recommended.map((w) => <WordRow key={w.id} w={w} right={<span className={`text-xs ${w.reason === "복습 예정" ? "text-sun" : "text-leaf-600"}`}>{w.reason}</span>} />)}
              </ul>
            </Section>
          )}

          {d.weak_words.length > 0 && (
            <Section title={`취약 단어 ${d.weak_count}개`} more={{ to: "/mistakes", label: "오답 노트" }}>
              <ul className="space-y-2">
                {d.weak_words.map((w) => (
                  <WordRow key={w.id} w={w} right={
                    <span className="text-xs text-berry inline-flex items-center gap-0.5"><AlertTriangle className="size-3.5" aria-hidden />
                      최근 {Math.round(w.recent_accuracy * 100)}% · 오답 {w.wrong_count}</span>} />
                ))}
              </ul>
            </Section>
          )}

          {d.recent_songs.length > 0 && (
            <Section title="최근 학습한 노래" more={{ to: "/songs", label: "음악 학습" }}>
              <ul className="space-y-2">
                {d.recent_songs.map((s) => (
                  <li key={s.id}>
                    <Link to={`/songs/${s.id}`}>
                      <Card className="p-3 flex items-center gap-3 hover:bg-leaf-50">
                        <Music className="size-5 text-leaf-600 shrink-0" aria-hidden />
                        <div className="flex-1 min-w-0 space-y-1">
                          <p className="text-sm font-medium truncate"><span className="jp" lang="ja">{s.title}</span> <span className="text-muted font-normal">· {s.artist}</span></p>
                          <ProgressBar value={s.completion} label={`${s.title} 암기 완료율`} />
                        </div>
                        <span className="text-xs text-muted shrink-0">암기 {s.mastered}/{s.word_count}</span>
                      </Card>
                    </Link>
                  </li>
                ))}
              </ul>
            </Section>
          )}

          <Section title="최근 추가한 단어" more={{ to: "/words", label: "전체 보기" }}>
            {d.recent_words.length === 0 ? <p className="text-sm text-muted">아직 단어가 없습니다.</p> : (
              <ul className="space-y-2">
                {d.recent_words.map((w) => <WordRow key={w.id} w={w} right={<StatusBadge status={w.status} />} />)}
              </ul>
            )}
          </Section>

          {aiEnabled === false && (
            <Card className="p-3 flex gap-2 items-start text-sm bg-sky/5">
              <Sparkles className="size-4 text-sky mt-0.5 shrink-0" aria-hidden />
              <p className="text-muted">{authRequired ? "AI 기능을 쓰려면 Gemini API Key가 필요합니다(더보기 → 내 계정에서 등록)." : "AI 기능이 꺼져 있습니다(backend/.env 의 GEMINI_API_KEY 미설정)."} 단어장·학습·통계는 그대로 쓸 수 있어요.</p>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

function TodayCard({ d, busy, onStart }: { d: Dashboard; busy: boolean; onStart: () => void }) {
  const rate = d.goal_rate;
  const p = d.plan;
  return (
    <Card className="p-4 space-y-3">
      <div className="flex items-center gap-2">
        <Target className="size-5 text-leaf-600" aria-hidden />
        <h2 className="font-bold flex-1">오늘의 학습 목표</h2>
        <Link to="/settings#goals" className="text-xs text-leaf-600 inline-flex items-center gap-0.5 h-8 px-1"><Pencil className="size-3.5" aria-hidden />목표 바꾸기</Link>
      </div>
      <div className="flex items-baseline gap-2">
        <span className="text-3xl font-bold">{rate == null ? "-" : `${Math.round(rate * 100)}%`}</span>
        <span className="text-sm text-muted">{rate == null ? "설정된 목표가 없습니다" : "목표 달성률"} · 오늘 학습한 단어 {d.studied_today}개</span>
      </div>
      <ul className="space-y-2">
        {d.goals.map((g) => (
          <li key={g.key} className="text-sm">
            <div className="flex justify-between mb-1">
              <span>{g.label}</span>
              <span className="text-muted">{g.target ? `${g.done} / ${g.target}` : `${g.done} (목표 없음)`}{g.rate === 1 && " ✓"}</span>
            </div>
            {g.target > 0 && <ProgressBar value={g.rate ?? 0} label={`${g.label} 목표 달성률`} />}
          </li>
        ))}
      </ul>
      <div className="rounded-xl bg-leaf-50/70 p-3 text-sm space-y-1">
        <p className="font-medium flex items-center gap-1"><CalendarClock className="size-4 text-leaf-600" aria-hidden />남은 학습 계획</p>
        {p.total ? (
          <p>복습 <b>{p.review}</b>개 먼저 → 신규 <b>{p.new}</b>개</p>
        ) : (
          <p>{d.due_now ? `목표는 채웠어요. 복습할 단어가 ${d.due_now}개 더 있습니다.` : "오늘 계획한 학습을 모두 마쳤어요."}</p>
        )}
        {p.note && <p className="text-xs text-muted">{p.note}</p>}
      </div>
      <Button className="w-full" loading={busy} onClick={onStart}>
        <Play className="size-4" aria-hidden />{p.total ? `오늘의 학습 시작 (${p.total}개)` : "학습 센터로"}
      </Button>
    </Card>
  );
}

function Section({ title, more, children }: { title: string; more?: { to: string; label: string }; children: React.ReactNode }) {
  return (
    <section>
      <div className="flex items-center justify-between mb-2">
        <h2 className="font-bold">{title}</h2>
        {more && <Link to={more.to} className="text-sm text-leaf-600 inline-flex items-center h-8">{more.label}<ChevronRight className="size-4" aria-hidden /></Link>}
      </div>
      {children}
    </section>
  );
}

function WordRow({ w, right }: { w: WordBrief; right: React.ReactNode }) {
  return (
    <li>
      <Link to={`/words/${w.id}`}>
        <Card className="px-4 py-2.5 flex items-center gap-3 hover:bg-leaf-50">
          <Furigana text={w.surface} reading={w.hiragana} className="text-lg shrink-0" />
          <span className="flex-1 min-w-0 text-sm text-muted truncate">{w.meaning || "뜻 미입력"}</span>
          <span className="shrink-0">{right}</span>
        </Card>
      </Link>
    </li>
  );
}

function Stat({ label, value, hint }: { label: string; value: number; hint?: string }) {
  return (
    <Card className="p-2.5 text-center">
      <p className="text-[11px] text-muted">{label}</p>
      <p className="text-xl font-bold mt-0.5">{value.toLocaleString()}</p>
      {hint && <p className="text-[10px] text-leaf-600">{hint}</p>}
    </Card>
  );
}
