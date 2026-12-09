import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bar, BarChart, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CalendarCheck, Layers, ListChecks } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { StudySummary } from "../api/types";
import { TopBar } from "../components/AppShell";
import { ProgressBar } from "../components/song-bits";
import { Button, Card, ErrorBox, Spinner } from "../components/ui";
import { useApp } from "../lib/AppContext";
import { speechSupported } from "../lib/speech";
import { pickDirection, saveFlash } from "../lib/study";

const DOW = ["일", "월", "화", "수", "목", "금", "토"];

/** 복습 센터 — 지금 복습할 단어, 오늘 목표 대비 진행, 다음 7일 복습 일정(실제 예정일 기준). */
export default function ReviewPage() {
  const nav = useNavigate();
  const { toast } = useApp();
  const [s, setS] = useState<StudySummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = () => {
    setError(null);
    api.studySummary().then(setS).catch((e) => setError(e instanceof ApiError ? e.message : "복습 정보를 불러오지 못했습니다."));
  };
  useEffect(load, []);

  const startFlash = async () => {
    setBusy("flash");
    try {
      const { cards } = await api.studyQueue({ mode: "due", limit: 200, shuffle: false });
      if (!cards.length) { toast("지금 복습할 단어가 없습니다.", "info"); return; }
      saveFlash({ cards, dirs: cards.map((c) => pickDirection(c, ["jp_ko"], speechSupported())), index: 0, directions: ["jp_ko"],
        counts: { 1: 0, 2: 0, 3: 0, 4: 0 }, requeued: {}, label: "오늘의 복습", startedAt: new Date().toISOString() });
      nav("/study/flashcards");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "복습을 시작하지 못했습니다.", "error");
    } finally { setBusy(null); }
  };

  const startQuiz = async () => {
    setBusy("quiz");
    try {
      const q = await api.createQuiz({ mode: "due", limit: 30, shuffle: true }, ["mc_meaning", "in_meaning", "mc_reading"]);
      nav(`/study/quiz?session=${q.id}`);
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "퀴즈를 만들지 못했습니다.", "error");
    } finally { setBusy(null); }
  };

  if (error) return <div><TopBar title="복습 센터" back="/study" /><ErrorBox message={error} onRetry={load} /></div>;
  if (!s) return <div><TopBar title="복습 센터" back="/study" /><Spinner /></div>;

  const goal = s.goals.goal_review_words;
  const done = s.today.reviewed_words;
  const data = s.upcoming.map((u) => {
    const d = new Date(`${u.date}T00:00:00`);
    return { ...u, label: `${d.getMonth() + 1}/${d.getDate()}(${DOW[d.getDay()]})` };
  });
  const hasUpcoming = data.some((d) => d.count > 0);

  return (
    <div>
      <TopBar title="복습 센터" back="/study" />
      <div className="p-4 space-y-4">
        <Card className="p-4">
          <div className="flex items-baseline justify-between">
            <p className="font-bold">지금 복습할 단어</p>
            <p className="text-3xl font-bold tabular-nums text-leaf-600">{s.due_now}</p>
          </div>
          <p className="text-xs text-muted mt-1">복습 예정 시간이 지난 단어가 자동으로 들어옵니다. 오늘 안에 예정된 단어는 모두 {s.due_today}개입니다.</p>
          <div className="grid grid-cols-2 gap-2 mt-3">
            <Button onClick={startFlash} loading={busy === "flash"} disabled={!s.due_now}><Layers className="size-4" />플래시카드</Button>
            <Button variant="secondary" onClick={startQuiz} loading={busy === "quiz"} disabled={!s.due_now}><ListChecks className="size-4" />퀴즈</Button>
          </div>
        </Card>

        <Card className="p-4">
          <div className="flex items-baseline justify-between">
            <p className="font-bold">오늘 복습 목표</p>
            <p className="text-sm tabular-nums"><span className="text-xl font-bold">{done}</span> / {goal}개</p>
          </div>
          <div className="mt-2"><ProgressBar value={goal ? Math.min(done / goal, 1) : 0} label="오늘 복습 목표 진행률" /></div>
          {done >= goal && goal > 0 && <p className="text-xs text-leaf-600 mt-2 flex items-center gap-1"><CalendarCheck className="size-4" aria-hidden />오늘 목표를 달성했어요</p>}
        </Card>

        <Card className="p-4">
          <p className="font-bold">다음 7일 복습 예정</p>
          {hasUpcoming ? (
            <>
              <div className="h-44 mt-2" role="img" aria-label={`다음 7일 복습 예정: ${data.map((d) => `${d.label} ${d.count}개`).join(", ")}`}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data} margin={{ top: 18, right: 4, bottom: 0, left: 4 }}>
                    <XAxis dataKey="label" tickLine={false} interval={0} axisLine={{ stroke: "var(--color-line)" }} tick={{ fill: "var(--color-muted)", fontSize: 10 }} />
                    <YAxis hide allowDecimals={false} />
                    <Tooltip cursor={{ fill: "var(--color-leaf-50)" }} formatter={(v) => [`${v}개`, "복습 예정"]}
                      contentStyle={{ background: "var(--color-card)", border: "1px solid var(--color-line)", borderRadius: 12, fontSize: 12, color: "var(--color-ink)" }} />
                    <Bar dataKey="count" fill="var(--color-leaf-500)" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false}>
                      <LabelList dataKey="count" position="top" style={{ fill: "var(--color-ink)", fontSize: 11 }} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <table className="sr-only">
                <caption>다음 7일 복습 예정</caption>
                <tbody>{data.map((d) => <tr key={d.date}><th>{d.label}</th><td>{d.count}</td></tr>)}</tbody>
              </table>
            </>
          ) : (
            <p className="text-sm text-muted mt-1">다음 7일 안에 예정된 복습이 없습니다. 플래시카드로 단어를 학습하면 복습 일정이 생깁니다.</p>
          )}
        </Card>
      </div>
    </div>
  );
}
