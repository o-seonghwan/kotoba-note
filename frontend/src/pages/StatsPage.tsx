import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BarChart3, Flame, Info } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { CalendarData, StatsOverview, StatsPoint, Status } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Card, Chip, EmptyState, ErrorBox, Spinner } from "../components/ui";
import { ProgressBar } from "../components/song-bits";
import { Furigana } from "../components/word-bits";
import { POS_LABEL, STATUS_LABEL } from "../lib/labels";
import { QTYPE_GROUPS } from "../lib/study";

const PERIODS = [[7, "7일"], [30, "30일"], [90, "90일"], [365, "1년"], [0, "전체"]] as const;
const GROUPS = [["day", "일별"], ["week", "주별"], ["month", "월별"]] as const;
const QTYPE_LABEL: Record<string, string> = Object.fromEntries(QTYPE_GROUPS.flatMap((g) => g.types.map((t) => [t.value, t.label])));
const STATUS_ORDER: Status[] = ["unlearned", "started", "learning", "review_needed", "mastered"];
const TIP = { background: "var(--color-card)", border: "1px solid var(--color-line)", borderRadius: 12, fontSize: 12, color: "var(--color-ink)" };
const AXIS = { tickLine: false, axisLine: { stroke: "var(--color-line)" }, tick: { fill: "var(--color-muted)", fontSize: 10 } } as const;

function label(key: string, group: StatsOverview["period"]["group"]): string {
  const d = new Date(`${key.length === 7 ? key + "-01" : key}T00:00:00`);
  if (group === "month") return `${d.getFullYear() % 100}.${d.getMonth() + 1}`;
  return `${d.getMonth() + 1}/${d.getDate()}${group === "week" ? "~" : ""}`;
}
const pct = (v: number | null | undefined) => (v == null ? "-" : `${Math.round(v * 100)}%`);

/** 학습 통계 — 실제 학습 기록만 집계한다. 학습하지 않은 날은 0으로 보일 뿐 기록을 만들지 않는다. */
export default function StatsPage() {
  const [days, setDays] = useState<number>(30);
  const [group, setGroup] = useState<"day" | "week" | "month">("day");
  const [st, setSt] = useState<StatsOverview | null>(null);
  const [cal, setCal] = useState<CalendarData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setError(null);
    api.stats(days, group).then(setSt).catch((e) => setError(e instanceof ApiError ? e.message : "통계를 불러오지 못했습니다."));
  };
  useEffect(load, [days, group]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.calendar().then(setCal).catch(() => undefined); }, []);

  const series = useMemo(() => st?.series.map((p) => ({ ...p, label: label(p.key, st.period.group), accPct: p.accuracy == null ? null : Math.round(p.accuracy * 100) })) ?? [], [st]);
  const empty = st && st.totals.answers === 0 && st.totals.study_minutes === 0 && st.totals.added_words === 0 && st.totals.new_words === 0;

  return (
    <div>
      <TopBar title="학습 통계" back="/more" />
      <div className="p-4 space-y-4">
        {/* 필터: 한 줄 */}
        <div className="space-y-2" role="group" aria-label="기간 선택">
          <div className="flex gap-2 overflow-x-auto">
            {PERIODS.map(([v, l]) => <Chip key={v} active={days === v} onClick={() => setDays(v)}>{l}</Chip>)}
          </div>
          <div className="flex gap-2 overflow-x-auto" role="group" aria-label="묶음 단위">
            {GROUPS.map(([v, l]) => <Chip key={v} active={group === v} onClick={() => setGroup(v)}>{l}</Chip>)}
          </div>
          {st && st.period.group !== group && (
            <p className="text-xs text-muted">기간이 길어 {GROUPS.find((g) => g[0] === st.period.group)?.[1]}로 묶어 보여 줍니다.</p>
          )}
        </div>

        {error ? <ErrorBox message={error} onRetry={load} /> : !st ? <Spinner /> : (
          <>
            <div className="grid grid-cols-3 gap-2">
              <Tile label="연속 학습" value={`${st.streak.current}일`} sub={`최장 ${st.streak.longest}일`} icon={<Flame className={`size-4 ${st.streak.current ? "text-sun" : "text-muted"}`} aria-hidden />} />
              <Tile label="학습한 날" value={`${st.totals.studied_days}일`} sub={`${st.period.days}일 중`} />
              <Tile label="학습 시간" value={`${Math.round(st.totals.study_minutes)}분`}
                sub={st.totals.avg_minutes_per_studied_day != null ? `하루 평균 ${st.totals.avg_minutes_per_studied_day}분` : "기록 없음"} />
              <Tile label="정답률" value={pct(st.totals.accuracy)} sub={`${st.totals.answers}회 답함`} />
              <Tile label="처음 학습" value={`${st.totals.new_words}개`} sub={`복습 ${st.totals.reviewed_words}회`} />
              <Tile label="신규 등록" value={`${st.totals.added_words}개`} sub={`퀴즈 ${st.totals.quiz_questions}문제`} />
            </div>

            {empty && (
              <EmptyState icon={<BarChart3 className="size-6" />} title="이 기간에는 학습 기록이 없습니다"
                description="플래시카드나 퀴즈로 학습하면 실제 기록으로 통계가 쌓입니다." action={<Link to="/study" className="text-leaf-600 underline">학습 센터로</Link>} />
            )}

            {cal && <CalendarHeat cal={cal} />}

            <ChartCard title="학습량" desc="처음 학습한 단어와 복습한 단어 수"
              legend={[["var(--color-chart-1)", "처음 학습"], ["var(--color-chart-2)", "복습"]]}
              table={<SeriesTable rows={series} cols={[["new_words", "처음 학습"], ["reviewed_words", "복습"], ["quiz_questions", "퀴즈"]]} />}>
              <BarChart data={series} margin={{ top: 8, right: 4, bottom: 0, left: -18 }}>
                <CartesianGrid vertical={false} stroke="var(--color-line)" strokeOpacity={0.6} />
                <XAxis dataKey="label" {...AXIS} minTickGap={8} />
                <YAxis {...AXIS} allowDecimals={false} width={40} />
                <Tooltip cursor={{ fill: "var(--color-leaf-50)" }} contentStyle={TIP} formatter={(v, n) => [`${v}개`, n === "new_words" ? "처음 학습" : "복습"]} />
                <Bar dataKey="new_words" stackId="a" fill="var(--color-chart-1)" stroke="var(--color-card)" strokeWidth={1} maxBarSize={22} isAnimationActive={false} />
                <Bar dataKey="reviewed_words" stackId="a" fill="var(--color-chart-2)" stroke="var(--color-card)" strokeWidth={1} radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
              </BarChart>
            </ChartCard>

            <ChartCard title="정답률 변화" desc="퀴즈 답과 플래시카드 평가(‘다시’ = 오답). 답한 기록이 없는 구간은 비워 둡니다."
              table={<SeriesTable rows={series} cols={[["accPct", "정답률(%)"], ["answers", "답한 수"]]} />}>
              <LineChart data={series} margin={{ top: 8, right: 8, bottom: 0, left: -6 }}>
                <CartesianGrid vertical={false} stroke="var(--color-line)" strokeOpacity={0.6} />
                <XAxis dataKey="label" {...AXIS} minTickGap={8} />
                <YAxis {...AXIS} domain={[0, 100]} ticks={[0, 50, 100]} unit="%" width={44} />
                <Tooltip contentStyle={TIP} formatter={(v, _n, item) => [`${v}% (${(item.payload as StatsPoint).answers}회)`, "정답률"]} />
                <Line dataKey="accPct" stroke="var(--color-chart-1)" strokeWidth={2} dot={{ r: 3, strokeWidth: 0, fill: "var(--color-chart-1)" }}
                  connectNulls={false} isAnimationActive={false} />
              </LineChart>
            </ChartCard>

            <ChartCard title="학습 시간" desc="문항당 최대 60초까지만 셉니다(자리를 비운 시간 제외)."
              table={<SeriesTable rows={series} cols={[["study_minutes", "분"]]} />}>
              <BarChart data={series} margin={{ top: 8, right: 4, bottom: 0, left: -18 }}>
                <CartesianGrid vertical={false} stroke="var(--color-line)" strokeOpacity={0.6} />
                <XAxis dataKey="label" {...AXIS} minTickGap={8} />
                <YAxis {...AXIS} width={40} />
                <Tooltip cursor={{ fill: "var(--color-leaf-50)" }} contentStyle={TIP} formatter={(v) => [`${v}분`, "학습 시간"]} />
                <Bar dataKey="study_minutes" fill="var(--color-chart-1)" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
              </BarChart>
            </ChartCard>

            <ChartCard title="날짜별 신규 등록 단어" desc="사진 스캔·노래·직접 추가·가져오기로 단어장에 들어온 단어 수"
              table={<SeriesTable rows={series} cols={[["added_words", "등록"]]} />}>
              <BarChart data={series} margin={{ top: 8, right: 4, bottom: 0, left: -18 }}>
                <CartesianGrid vertical={false} stroke="var(--color-line)" strokeOpacity={0.6} />
                <XAxis dataKey="label" {...AXIS} minTickGap={8} />
                <YAxis {...AXIS} allowDecimals={false} width={40} />
                <Tooltip cursor={{ fill: "var(--color-leaf-50)" }} contentStyle={TIP} formatter={(v) => [`${v}개`, "신규 등록"]} />
                <Bar dataKey="added_words" fill="var(--color-chart-1)" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
              </BarChart>
            </ChartCard>

            <MasteredCard st={st} />

            <Card className="p-4 space-y-2">
              <h2 className="font-bold">단어 숙련도 분포 <span className="text-xs font-normal text-muted">현재</span></h2>
              <Bars items={STATUS_ORDER.map((s) => ({ key: s, label: STATUS_LABEL[s], value: st.status[s], total: sumStatus(st) }))} unit="개" />
            </Card>

            <Card className="p-4 space-y-2">
              <h2 className="font-bold">JLPT 수준별 학습 현황 <span className="text-xs font-normal text-muted">현재</span></h2>
              <p className="text-xs text-muted flex gap-1"><Info className="size-3.5 shrink-0 mt-0.5" aria-hidden />
                내 단어장에 저장된 단어 기준이며 JLPT 수준은 추정치입니다. 실제 JLPT 전체 어휘 학습률이나 합격 가능성을 뜻하지 않습니다.</p>
              {st.jlpt.length === 0 ? <p className="text-sm text-muted">단어가 없습니다.</p> : (
                <ul className="space-y-2.5">
                  {st.jlpt.map((j) => (
                    <li key={j.level} className="text-sm">
                      <div className="flex justify-between mb-1"><span>{j.level === "none" ? "수준 미상" : `${j.level} (추정)`}</span>
                        <span className="text-muted">암기 {j.mastered} · 학습 중 {j.learning} · 미학습 {j.unlearned}</span></div>
                      <Stack parts={[[j.mastered, "var(--color-chart-1)"], [j.learning, "var(--color-chart-2)"], [j.unlearned, "var(--color-line)"]]} total={j.total}
                        label={`${j.level} 전체 ${j.total}개 중 암기 완료 ${j.mastered}개`} />
                    </li>
                  ))}
                </ul>
              )}
              <Legend items={[["var(--color-chart-1)", "암기 완료"], ["var(--color-chart-2)", "학습 중"], ["var(--color-line)", "미학습"]]} />
            </Card>

            <Card className="p-4 space-y-2">
              <h2 className="font-bold">퀴즈 유형별 정답률</h2>
              {st.quiz_types.length === 0 ? <p className="text-sm text-muted">이 기간에 푼 퀴즈가 없습니다.</p> :
                <Bars items={st.quiz_types.map((q) => ({ key: q.type, label: QTYPE_LABEL[q.type] ?? q.type, value: q.accuracy, total: 1, note: `${q.correct}/${q.total}` }))} percent />}
            </Card>

            <Card className="p-4 space-y-2">
              <h2 className="font-bold">품사별 정답률</h2>
              <p className="text-xs text-muted">활용 문제는 제외합니다.</p>
              {st.pos.length === 0 ? <p className="text-sm text-muted">이 기간에 푼 퀴즈가 없습니다.</p> :
                <Bars items={st.pos.map((p) => ({ key: p.pos, label: POS_LABEL[p.pos] ?? p.pos, value: p.accuracy, total: 1, note: `${p.correct}/${p.total}` }))} percent />}
            </Card>

            <Card className="p-4 space-y-2">
              <h2 className="font-bold">자주 틀리는 단어</h2>
              {st.wrong_rank.length === 0 ? <p className="text-sm text-muted">이 기간에 틀린 퀴즈가 없습니다.</p> : (
                <ol className="space-y-1.5">
                  {st.wrong_rank.map((w, i) => (
                    <li key={w.word_id}>
                      <Link to={`/words/${w.word_id}`} className="flex items-center gap-3 rounded-xl px-2 py-1.5 hover:bg-leaf-50">
                        <span className="w-5 text-sm text-muted text-right">{i + 1}</span>
                        <Furigana text={w.surface} reading={w.hiragana} className="text-lg" />
                        <span className="flex-1 min-w-0 text-sm text-muted truncate">{w.meaning}</span>
                        <span className="text-sm text-berry shrink-0">오답 {w.wrong}/{w.attempts}</span>
                      </Link>
                    </li>
                  ))}
                </ol>
              )}
            </Card>

            <Card className="p-4 space-y-2">
              <h2 className="font-bold">노래별 학습 완료율 <span className="text-xs font-normal text-muted">현재</span></h2>
              {st.songs.length === 0 ? <p className="text-sm text-muted">저장한 노래가 없습니다.</p> : (
                <ul className="space-y-2.5">
                  {st.songs.map((s) => (
                    <li key={s.id}>
                      <Link to={`/songs/${s.id}`} className="block text-sm hover:bg-leaf-50 rounded-lg p-1 -m-1">
                        <div className="flex justify-between gap-2 mb-1">
                          <span className="truncate"><span className="jp" lang="ja">{s.title}</span> <span className="text-muted">· {s.artist}</span></span>
                          <span className="shrink-0 text-muted">{pct(s.completion)} · {s.mastered}/{s.word_count}</span>
                        </div>
                        <ProgressBar value={s.completion} label={`${s.title} 암기 완료율`} />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </>
        )}
      </div>
    </div>
  );
}

const sumStatus = (st: StatsOverview) => Object.values(st.status).reduce((a, b) => a + b, 0);

function Tile({ label, value, sub, icon }: { label: string; value: string; sub?: string; icon?: React.ReactNode }) {
  return (
    <Card className="p-2.5">
      <p className="text-[11px] text-muted flex items-center gap-1">{icon}{label}</p>
      <p className="text-lg font-bold leading-tight mt-0.5">{value}</p>
      {sub && <p className="text-[10px] text-muted truncate">{sub}</p>}
    </Card>
  );
}

function ChartCard({ title, desc, legend, table, children }: {
  title: string; desc?: string; legend?: [string, string][]; table: React.ReactNode; children: React.ReactElement;
}) {
  return (
    <Card className="p-4 space-y-2">
      <h2 className="font-bold">{title}</h2>
      {desc && <p className="text-xs text-muted">{desc}</p>}
      {legend && <Legend items={legend} />}
      <div className="h-44"><ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer></div>
      <details className="text-xs">
        <summary className="cursor-pointer text-leaf-600 h-8 inline-flex items-center">표로 보기</summary>
        {table}
      </details>
    </Card>
  );
}

function SeriesTable({ rows, cols }: { rows: (StatsPoint & { label: string; accPct: number | null })[]; cols: [keyof (StatsPoint & { accPct: number | null }), string][] }) {
  const shown = rows.filter((r) => cols.some(([k]) => r[k] != null && r[k] !== 0));
  if (!shown.length) return <p className="text-muted py-2">기록이 없습니다.</p>;
  return (
    <div className="max-h-48 overflow-y-auto mt-1">
      <table className="w-full text-left">
        <thead><tr className="text-muted"><th className="py-1 font-normal">구간</th>{cols.map(([, l]) => <th key={l} className="font-normal text-right">{l}</th>)}</tr></thead>
        <tbody>{shown.map((r) => <tr key={r.key} className="border-t border-line"><td className="py-1">{r.label}</td>{cols.map(([k, l]) => <td key={l} className="text-right">{r[k] ?? "-"}</td>)}</tr>)}</tbody>
      </table>
      <p className="text-muted mt-1">학습 기록이 있는 구간만 표시합니다.</p>
    </div>
  );
}

function Legend({ items }: { items: [string, string][] }) {
  return (
    <ul className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted">
      {items.map(([c, l]) => <li key={l} className="inline-flex items-center gap-1"><span className="size-2.5 rounded-sm" style={{ background: c }} aria-hidden />{l}</li>)}
    </ul>
  );
}

function Stack({ parts, total, label }: { parts: [number, string][]; total: number; label: string }) {
  return (
    <div className="h-2.5 rounded-full overflow-hidden flex gap-[2px] bg-card" role="img" aria-label={label}>
      {parts.filter(([n]) => n > 0).map(([n, c], i) => <div key={i} style={{ width: `${(n / Math.max(total, 1)) * 100}%`, background: c }} />)}
    </div>
  );
}

function Bars({ items, percent, unit = "" }: { items: { key: string; label: string; value: number; total: number; note?: string }[]; percent?: boolean; unit?: string }) {
  return (
    <ul className="space-y-2">
      {items.map((it) => {
        const ratio = percent ? it.value : it.value / Math.max(it.total, 1);
        return (
          <li key={it.key} className="text-sm">
            <div className="flex justify-between mb-1">
              <span>{it.label}</span>
              <span className="text-muted">{percent ? pct(it.value) : `${it.value}${unit}`}{it.note && ` · ${it.note}`}</span>
            </div>
            <div className="h-2 rounded-full bg-line/60 overflow-hidden"><div className="h-full rounded-full bg-[var(--color-chart-1)]" style={{ width: `${Math.round(ratio * 100)}%` }} /></div>
          </li>
        );
      })}
    </ul>
  );
}

function MasteredCard({ st }: { st: StatsOverview }) {
  const pts = st.mastered.points.map((p) => ({ ...p, label: label(p.date, "day") }));
  return (
    <Card className="p-4 space-y-2">
      <h2 className="font-bold">누적 암기 완료 단어</h2>
      <p className="text-xs text-muted">지금 {st.mastered.now}개. 학습한 날마다 기록한 값만 이어 그립니다(6단계 이전 날짜는 기록이 없어 비워 둡니다).
        암기 완료는 복습 결과에 따라 다시 줄 수 있습니다.</p>
      {pts.length < 2 ? (
        <p className="text-sm text-muted py-2">{pts.length ? `${pts[0].label}: ${pts[0].mastered}개 — 이틀 이상 학습하면 변화가 그래프로 보입니다.` : "이 기간에 기록이 없습니다."}</p>
      ) : (
        <div className="h-40">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={pts} margin={{ top: 8, right: 8, bottom: 0, left: -18 }}>
              <CartesianGrid vertical={false} stroke="var(--color-line)" strokeOpacity={0.6} />
              <XAxis dataKey="label" {...AXIS} minTickGap={8} />
              <YAxis {...AXIS} allowDecimals={false} width={40} />
              <Tooltip contentStyle={TIP} formatter={(v) => [`${v}개`, "암기 완료"]} />
              <Line dataKey="mastered" stroke="var(--color-chart-1)" strokeWidth={2} dot={{ r: 3, strokeWidth: 0, fill: "var(--color-chart-1)" }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}

const LEVEL_BG = ["var(--color-line)", "var(--color-leaf-100)", "var(--color-leaf-300)", "var(--color-leaf-500)", "var(--color-leaf-700)"];

/** 학습 달력(잔디) — 학습한 날만 색칠. 단계 = 그날 학습량(처음 학습+복습+퀴즈) 구간. */
function CalendarHeat({ cal }: { cal: CalendarData }) {
  const scroller = useRef<HTMLDivElement>(null);
  const byDate = useMemo(() => new Map(cal.days.map((d) => [d.date, d])), [cal]);
  const max = Math.max(1, ...cal.days.map((d) => d.count));
  const level = (n: number) => (n <= 0 ? 1 : Math.min(4, 1 + Math.floor((n / max) * 3.999)));
  const weeks: { date: string; inRange: boolean }[][] = [];
  const start = new Date(`${cal.start}T00:00:00`);
  const end = new Date(`${cal.end}T00:00:00`);
  for (let w = 0; ; w++) {
    const col = [];
    for (let i = 0; i < 7; i++) {
      const d = new Date(start);
      d.setDate(start.getDate() + w * 7 + i);
      const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      col.push({ date: iso, inRange: d <= end });
    }
    weeks.push(col);
    if (!col[6].inRange || col[6].date === cal.end) break;
  }
  useEffect(() => { scroller.current?.scrollTo({ left: scroller.current.scrollWidth }); }, [cal]);
  return (
    <Card className="p-4 space-y-2">
      <h2 className="font-bold">학습 달력 <span className="text-xs font-normal text-muted">최근 1년 · 학습한 날 {cal.days.length}일</span></h2>
      <div ref={scroller} className="overflow-x-auto pb-1">
        <div className="flex gap-[3px] w-max" role="img" aria-label={`최근 1년 동안 학습한 날 ${cal.days.length}일`}>
          {weeks.map((col, i) => (
            <div key={i} className="flex flex-col gap-[3px]">
              {col.map((c) => {
                const rec = byDate.get(c.date);
                return (
                  <span key={c.date} className="size-[11px] rounded-[2px]"
                    style={{ background: !c.inRange ? "transparent" : rec ? LEVEL_BG[level(rec.count)] : LEVEL_BG[0], opacity: rec || !c.inRange ? 1 : 0.55 }}
                    title={c.inRange ? `${c.date} · ${rec ? `학습량 ${rec.count} · ${rec.minutes}분` : "학습 기록 없음"}` : undefined} />
                );
              })}
            </div>
          ))}
        </div>
      </div>
      <div className="flex items-center justify-end gap-1 text-[11px] text-muted">
        적음 {LEVEL_BG.slice(1).map((c) => <span key={c} className="size-[11px] rounded-[2px]" style={{ background: c }} aria-hidden />)} 많음
      </div>
    </Card>
  );
}
