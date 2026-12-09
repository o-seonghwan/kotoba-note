import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, History, Plus, Sparkles, X, XCircle } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { CompareResult, CompareSuggestions, Formality } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, Chip, inputCls } from "../components/ui";
import { SpeakButton } from "../components/word-bits";
import { useApp } from "../lib/AppContext";

const FORMALITY: Record<Formality, string> = { casual: "구어·친근", neutral: "중립", polite: "정중", formal: "격식", written: "문어" };

/** 단어 비교 — 비슷한 단어 2~4개의 뜻·차이·상황·빈도(질적 설명)·격식·예문·실수·퀴즈. */
export default function ComparePage() {
  const { toast } = useApp();
  const [words, setWords] = useState<string[]>([]);
  const [input, setInput] = useState("");
  const [sug, setSug] = useState<CompareSuggestions | null>(null);
  const [result, setResult] = useState<CompareResult | null>(null);
  const [busy, setBusy] = useState(false);

  const loadSug = () => api.compareSuggestions().then(setSug).catch(() => undefined);
  useEffect(() => { loadSug(); }, []);

  const add = () => {
    const w = input.trim();
    if (!w) return;
    if (words.length >= 4) { toast("최대 4개까지 비교할 수 있습니다.", "info"); return; }
    if (!words.includes(w)) setWords([...words, w]);
    setInput("");
  };

  const run = async (ws = words, fromHistory = false) => {
    setBusy(true);
    setWords(ws);
    try {
      setResult(fromHistory ? await api.compareCached(ws) : await api.compare(ws));
      if (!fromHistory) loadSug();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "비교하지 못했습니다.", "error");
    } finally { setBusy(false); }
  };

  const ai = !!sug?.ai_available;
  return (
    <div>
      <TopBar title="단어 비교" back="/study" />
      <div className="p-4 space-y-4">
        <Card className="p-4 space-y-3">
          <p className="text-sm font-bold">비교할 단어 (2~4개)</p>
          <div className="flex flex-wrap gap-2 min-h-9">
            {words.map((w) => (
              <span key={w} className="h-9 pl-3 pr-1 rounded-full bg-leaf-50 border border-leaf-300 inline-flex items-center gap-1">
                <span className="jp" lang="ja">{w}</span>
                <button type="button" className="size-7 inline-flex items-center justify-center text-muted" aria-label={`${w} 빼기`} onClick={() => setWords(words.filter((x) => x !== w))}><X className="size-4" /></button>
              </span>
            ))}
            {!words.length && <span className="text-sm text-muted self-center">아래 추천에서 고르거나 직접 입력하세요.</span>}
          </div>
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); add(); }}>
            <input className={`${inputCls} jp`} lang="ja" placeholder="예: 聞く" value={input} onChange={(e) => setInput(e.target.value)} aria-label="비교할 단어 입력" maxLength={30} />
            <Button type="submit" variant="secondary" className="shrink-0 whitespace-nowrap" disabled={words.length >= 4}><Plus className="size-4" />추가</Button>
          </form>
          {ai ? (
            <>
              <Button className="w-full" disabled={words.length < 2} loading={busy} onClick={() => run()}><Sparkles className="size-4" />비교하기</Button>
              <p className="text-[11px] text-muted">단어(와 내 단어장의 뜻)를 Gemini로 보냅니다. 같은 묶음은 저장된 결과를 다시 씁니다. 사용 빈도는 수치 없이 설명으로만 보여 줍니다.</p>
            </>
          ) : sug && <p className="text-sm text-muted">AI 기능이 꺼져 있어 새 비교는 할 수 없습니다. 아래 '이전에 비교한 단어'는 다시 볼 수 있습니다.</p>}
        </Card>

        {result && <ResultView r={result} />}

        {sug && (
          <section className="space-y-3" aria-label="추천">
            {sug.history.length > 0 && (
              <Suggest title="이전에 비교한 단어" icon={<History className="size-4" aria-hidden />}
                groups={sug.history.map((h) => ({ words: h.words, reason: "" }))} onPick={(ws) => run(ws, true)} />
            )}
            {sug.from_wordbook.length > 0 && <Suggest title="내 단어장에서 추천" groups={sug.from_wordbook} onPick={(ws) => setWords(ws)} />}
            <Suggest title="자주 헷갈리는 예시" groups={sug.presets} onPick={(ws) => setWords(ws)} />
          </section>
        )}
      </div>
    </div>
  );
}

function Suggest({ title, icon, groups, onPick }: { title: string; icon?: React.ReactNode; groups: { words: string[]; reason: string }[]; onPick: (ws: string[]) => void }) {
  return (
    <div>
      <h2 className="text-sm font-bold mb-1.5 flex items-center gap-1">{icon}{title}</h2>
      <div className="flex flex-wrap gap-2">
        {groups.map((g) => (
          <Chip key={g.words.join("|")} onClick={() => onPick(g.words)}>
            <span className="jp" lang="ja">{g.words.join(" · ")}</span>
            {g.reason && g.reason !== "예시" && <span className="text-[11px] text-muted ml-1">{g.reason}</span>}
          </Chip>
        ))}
      </div>
    </div>
  );
}

function ResultView({ r }: { r: CompareResult }) {
  return (
    <div className="space-y-3">
      <p className="text-[11px] text-muted">AI가 만든 설명입니다 — 사전과 함께 확인하세요{r.cached ? " · 저장된 결과" : ""}.</p>
      {r.difference && <Card className="p-4 bg-leaf-50/60"><p className="text-xs text-muted mb-1">한눈에 보는 차이</p><p>{r.difference}</p></Card>}
      {r.words.map((w) => (
        <Card key={w.word} className="p-4 space-y-2 text-sm">
          <div className="flex items-center gap-2">
            <div className="flex-1">
              <p className="jp text-2xl font-bold" lang="ja">{w.word} {w.reading && <span className="text-sm font-normal text-muted">{w.reading}</span>}</p>
              <p className="font-medium">{w.meaning_ko}</p>
            </div>
            {w.formality && <span className="text-xs rounded-full bg-line/50 px-2 h-6 inline-flex items-center">{FORMALITY[w.formality]}</span>}
            <SpeakButton text={w.reading || w.word} />
          </div>
          {r.in_wordbook[w.word] && <Link to={`/words/${r.in_wordbook[w.word]}`} className="text-xs text-leaf-600 underline">내 단어장에서 보기</Link>}
          <Row label="의미 차이" text={w.nuance_ko} />
          <Row label="사용 상황" text={w.usage_ko} />
          <Row label="사용 빈도 (설명)" text={w.frequency_note_ko} />
          {r.examples.filter((e) => e.word === w.word).map((e, i) => (
            <div key={i} className="rounded-xl bg-paper p-2">
              <p className="jp" lang="ja">{e.sentence}</p>
              {e.translation_ko && <p className="text-xs text-muted">{e.translation_ko}</p>}
            </div>
          ))}
        </Card>
      ))}
      {r.mistakes.length > 0 && (
        <Card className="p-4 text-sm">
          <p className="font-bold mb-1">자주 하는 실수</p>
          <ul className="list-disc pl-5 space-y-1">{r.mistakes.map((m, i) => <li key={i}>{m}</li>)}</ul>
        </Card>
      )}
      {r.quiz.length > 0 && (
        <section className="space-y-2" aria-label="비교 퀴즈">
          <h2 className="font-bold">비교 퀴즈</h2>
          {r.quiz.map((q, i) => <QuizItem key={`${r.input.join()}-${i}`} n={i + 1} q={q} />)}
        </section>
      )}
    </div>
  );
}

function Row({ label, text }: { label: string; text: string }) {
  if (!text) return null;
  return <p><span className="text-xs text-muted mr-1">{label}</span>{text}</p>;
}

function QuizItem({ n, q }: { n: number; q: CompareResult["quiz"][number] }) {
  const [pick, setPick] = useState<number | null>(null);
  return (
    <Card className="p-3 space-y-2">
      <p className="jp" lang="ja">{n}. {q.sentence}</p>
      <div className="flex flex-wrap gap-2">
        {q.choices.map((c, i) => {
          const done = pick !== null;
          const cls = !done ? "border-line" : i === q.answer ? "border-leaf-500 bg-leaf-50" : i === pick ? "border-berry bg-berry/10" : "border-line opacity-60";
          return (
            <button key={c} type="button" disabled={done} onClick={() => setPick(i)} className={`h-10 px-4 rounded-xl border jp inline-flex items-center gap-1 ${cls}`} lang="ja">
              {c}
              {done && i === q.answer && <CheckCircle2 className="size-4 text-leaf-600" aria-label="정답" />}
              {done && i === pick && i !== q.answer && <XCircle className="size-4 text-berry" aria-label="고른 답(오답)" />}
            </button>
          );
        })}
      </div>
      {pick !== null && (
        <p className="text-sm">
          <span className={pick === q.answer ? "text-leaf-600 font-bold" : "text-berry font-bold"}>{pick === q.answer ? "정답" : "오답"}</span>
          {q.translation && <span className="text-muted"> · {q.translation}</span>}
          {q.explanation && <span className="block text-muted">{q.explanation}</span>}
        </p>
      )}
    </Card>
  );
}
