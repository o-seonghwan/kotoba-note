import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AlertTriangle, ChevronRight, Eye, EyeOff, ListChecks, Search, Sparkles } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { ConjExplain, ConjTable, ConjTarget } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, Chip, EmptyState, ErrorBox, Spinner, inputCls } from "../components/ui";
import { Furigana, SpeakButton, StatusBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { POS_LABEL } from "../lib/labels";

const POS_FILTER = [["", "전체"], ["verb", "동사"], ["i_adj", "い형용사"], ["na_adj", "な형용사"]] as const;

/** 활용 학습 — 단어장의 동사·형용사 활용표(규칙으로 계산), 가리고 외우기, 활용 퀴즈. */
export default function ConjugationPage() {
  const [params, setParams] = useSearchParams();
  const wordId = Number(params.get("word")) || null;
  return wordId ? <TableView wordId={wordId} onBack={() => setParams({})} /> : <TargetList onPick={(id) => setParams({ word: String(id) })} />;
}

function TargetList({ onPick }: { onPick: (id: number) => void }) {
  const nav = useNavigate();
  const [pos, setPos] = useState("");
  const [q, setQ] = useState("");
  const [items, setItems] = useState<ConjTarget[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    api.conjWords({ pos: pos || undefined, q: q.trim() || undefined }).then(setItems)
      .catch((e) => setError(e instanceof ApiError ? e.message : "단어를 불러오지 못했습니다."));
  }, [pos, q]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load]);

  const startQuiz = () => nav("/study", { state: { preset: {
    kind: "quiz", types: ["conj_mc", "conj_input"], label: "활용 퀴즈",
    scope: { mode: "all", pos: pos ? [pos] : ["verb", "i_adj", "na_adj"] },
  } } });

  return (
    <div>
      <TopBar title="활용 학습" back="/study" />
      <div className="p-4 space-y-3">
        <Button className="w-full" onClick={startQuiz} disabled={!items?.length}><ListChecks className="size-5" />활용 퀴즈 시작 (고르기·입력)</Button>
        <p className="text-xs text-muted">활용형은 그룹별 규칙으로 계산합니다(行く·来る·する·ある 등 예외 포함). 활용 문제 결과는 오답 노트에는 남지만 단어 숙련도에는 넣지 않습니다.</p>
        <label className="relative block">
          <Search className="size-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
          <input className={`${inputCls} pl-9`} placeholder="단어 검색 (표기·읽기)" value={q} onChange={(e) => setQ(e.target.value)} aria-label="단어 검색" />
        </label>
        <div className="flex gap-2 flex-wrap">
          {POS_FILTER.map(([v, l]) => <Chip key={v} active={pos === v} onClick={() => setPos(v)}>{l}</Chip>)}
        </div>
        {error ? <ErrorBox message={error} onRetry={load} /> : !items ? <Spinner /> : !items.length ? (
          <EmptyState icon={<ListChecks className="size-6" />} title="활용할 단어가 없습니다"
            description="단어장에 품사가 동사·い형용사·な형용사인 단어를 추가하면 여기에 나타납니다."
            action={<Link to="/words/new" className="text-leaf-600 underline">단어 추가</Link>} />
        ) : (
          <ul className="space-y-2">
            {items.map((w) => (
              <li key={w.id}>
                <button type="button" onClick={() => onPick(w.id)} className="w-full text-left">
                  <Card className="p-3 flex items-center gap-3 hover:bg-leaf-50">
                    <div className="flex-1 min-w-0">
                      <Furigana text={w.surface} reading={w.hiragana} className="text-lg font-bold" />
                      <p className="text-xs text-muted truncate">{POS_LABEL[w.pos]} · {w.group_label} · {w.meanings.join(", ")}</p>
                    </div>
                    <StatusBadge status={w.status} />
                    <ChevronRight className="size-5 text-muted" aria-hidden />
                  </Card>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function TableView({ wordId, onBack }: { wordId: number; onBack: () => void }) {
  const { aiEnabled, toast } = useApp();
  const [t, setT] = useState<ConjTable | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hide, setHide] = useState(false);
  const [shown, setShown] = useState<Set<string>>(new Set());
  const [ai, setAi] = useState<ConjExplain | null>(null);
  const [aiBusy, setAiBusy] = useState(false);

  const load = useCallback(() => {
    setError(null);
    api.conjTable(wordId).then(setT).catch((e) => setError(e instanceof ApiError ? e.message : "활용표를 불러오지 못했습니다."));
  }, [wordId]);
  useEffect(load, [load]);

  const explain = async () => {
    setAiBusy(true);
    try { setAi(await api.conjExplain(wordId)); }
    catch (e) { toast(e instanceof ApiError ? e.message : "AI 설명을 받지 못했습니다.", "error"); }
    finally { setAiBusy(false); }
  };

  const header = <TopBar title="활용표" back actions={undefined} />;
  if (error) return <div>{header}<ErrorBox message={error} onRetry={load} /></div>;
  if (!t) return <div>{header}<Spinner /></div>;
  const labelOf = (ft: string) => t.forms.find((f) => f.form_type === ft)?.label ?? ft;

  return (
    <div>
      <TopBar title="활용표" back="/conjugation" actions={<button className="text-sm text-muted px-3 h-10" onClick={onBack}>목록</button>} />
      <div className="p-4 space-y-4">
        <Card className="p-4 flex items-center gap-3">
          <Link to={`/words/${t.word.id}`} className="flex-1 min-w-0">
            <Furigana text={t.word.surface} reading={t.word.hiragana} className="text-3xl font-bold" />
            <p className="text-sm mt-1">{t.word.meanings.join(", ")}</p>
          </Link>
          <SpeakButton text={t.word.hiragana || t.word.surface} />
        </Card>

        {t.error ? (
          <div className="rounded-xl bg-berry/10 p-3 text-sm flex gap-2">
            <AlertTriangle className="size-4 text-berry shrink-0 mt-0.5" aria-hidden />
            <span>{t.error} <Link to={`/words/${t.word.id}/edit`} className="underline text-leaf-600">단어 고치기</Link></span>
          </div>
        ) : (
          <>
            <Card className="p-3 text-sm">
              <p className="font-bold">{t.group_label}{t.group_source === "rule" && <span className="ml-1 text-xs font-normal text-muted">(형태소 사전으로 판정 — 틀리면 단어 편집에서 그룹을 지정하세요)</span>}</p>
              {t.group_rule && <p className="text-muted mt-1">{t.group_rule}</p>}
            </Card>

            <div className="flex items-center justify-between">
              <h2 className="font-bold">{hide ? "가리고 외우기" : "암기표"}</h2>
              <button type="button" className="text-sm text-leaf-600 inline-flex items-center gap-1 h-9 px-2"
                onClick={() => { setHide((h) => !h); setShown(new Set()); }}>
                {hide ? <><Eye className="size-4" aria-hidden />모두 보기</> : <><EyeOff className="size-4" aria-hidden />가리고 외우기</>}
              </button>
            </div>
            <ul className="divide-y divide-line rounded-2xl border border-line bg-card">
              {t.forms.map((f) => {
                const covered = hide && !shown.has(f.form_type) && f.form_type !== "dictionary" && f.form_type !== "present";
                return (
                  <li key={f.form_type} className="p-3 flex items-center gap-3">
                    <span className="w-20 shrink-0 text-sm text-muted">{f.label}</span>
                    <div className="flex-1 min-w-0">
                      {covered ? (
                        <button type="button" className="h-9 px-3 rounded-lg bg-line/50 text-sm text-muted" onClick={() => setShown((s) => new Set(s).add(f.form_type))}>
                          눌러서 확인
                        </button>
                      ) : (
                        <>
                          <Furigana text={f.form} reading={f.reading} className="text-lg font-medium" />
                          {f.accepted.filter((a) => a !== f.form).length > 0 && <p className="jp text-xs text-muted" lang="ja">= {f.accepted.filter((a) => a !== f.form).join(" / ")}</p>}
                          <p className="text-xs text-muted">{f.irregular && <span className="text-berry font-medium mr-1">예외</span>}{f.rule}</p>
                        </>
                      )}
                    </div>
                    {!covered && <SpeakButton text={f.reading || f.form} size="sm" />}
                  </li>
                );
              })}
            </ul>

            {aiEnabled ? (
              ai ? (
                <Card className="p-4 space-y-2 text-sm">
                  <p className="font-bold flex items-center gap-1"><Sparkles className="size-4 text-sky" aria-hidden />AI 설명 <span className="text-xs font-normal text-muted">(참고용{ai.cached ? " · 저장된 결과" : ""})</span></p>
                  {ai.notes && <p>{ai.notes}</p>}
                  {ai.exceptions.length > 0 && <ul className="list-disc pl-5 space-y-0.5">{ai.exceptions.map((x, i) => <li key={i}>{x}</li>)}</ul>}
                  {ai.corrections.length > 0 && (
                    <div className="rounded-xl bg-sun/10 p-3 space-y-1">
                      <p className="font-medium text-sun">확인 필요 — 규칙 결과와 다른 AI 제안</p>
                      {ai.corrections.map((c) => (
                        <p key={c.form_type}>{labelOf(c.form_type)}: <span className="jp" lang="ja">{c.suggested_form}</span> — {c.reason_ko}</p>
                      ))}
                      <p className="text-xs text-muted">활용표는 바꾸지 않았습니다. 사전으로 확인한 뒤 판단하세요.</p>
                    </div>
                  )}
                </Card>
              ) : (
                <div>
                  <Button variant="secondary" className="w-full" loading={aiBusy} onClick={explain}><Sparkles className="size-4" />AI로 예외·주의점 설명 듣기</Button>
                  <p className="text-[11px] text-muted mt-1">단어와 활용표를 Gemini로 보냅니다. AI는 표를 바꾸지 않고 설명·확인할 점만 알려 줍니다.</p>
                </div>
              )
            ) : <p className="text-xs text-muted">AI가 꺼져 있어도 활용표·퀴즈는 그대로 쓸 수 있습니다.</p>}
          </>
        )}
      </div>
    </div>
  );
}
