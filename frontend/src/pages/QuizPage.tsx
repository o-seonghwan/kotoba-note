import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { CheckCircle2, Clock, Eye, Lightbulb, Loader2, MinusCircle, Sparkles, Volume2, XCircle } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { ErrorType, QuizQuestion, QuizSession } from "../api/types";
import { TopBar } from "../components/AppShell";
import { ProgressBar } from "../components/song-bits";
import { Button, Card, Chip, ConfirmDialog, ErrorBox, Spinner, inputCls } from "../components/ui";
import { Furigana, SpeakButton } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { loadJapaneseVoices, speakJapanese, speechSupported } from "../lib/speech";
import { POS_LABEL } from "../lib/labels";
import { ERROR_TYPE_LABEL, formatDuration, pickDirection, saveFlash } from "../lib/study";

export default function QuizPage() {
  const [params] = useSearchParams();
  const sessionId = Number(params.get("session"));
  const nav = useNavigate();
  const { toast } = useApp();
  const [session, setSession] = useState<QuizSession | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState(0);
  const [confirmEnd, setConfirmEnd] = useState(false);

  const load = useCallback(() => {
    if (!sessionId) { setError("퀴즈 정보가 없습니다. 학습 센터에서 퀴즈를 시작해 주세요."); return; }
    setError(null);
    api.getQuiz(sessionId).then((s) => {
      setSession(s);
      const firstOpen = s.questions.findIndex((q) => !q.answered);
      setCurrent(firstOpen === -1 ? s.questions.length : firstOpen);
    }).catch((e) => setError(e instanceof ApiError ? e.message : "퀴즈를 불러오지 못했습니다."));
  }, [sessionId]);
  useEffect(load, [load]);

  const replaceQuestion = (q: QuizQuestion) =>
    setSession((s) => (s ? { ...s, questions: s.questions.map((x) => (x.index === q.index ? q : x)) } : s));

  const exam = session?.mode === "exam";
  const remaining = useCountdown(session && !session.finished_at ? session.deadline : null, session?.server_now);
  useEffect(() => {
    // 제한 시간이 끝나면 서버가 시험을 자동 종료한다 — 다시 불러와 결과를 보여 준다
    if (remaining === 0) { const t = setTimeout(load, 1500); return () => clearTimeout(t); }
  }, [remaining === 0]); // eslint-disable-line react-hooks/exhaustive-deps

  const finish = async () => {
    setConfirmEnd(false);
    try {
      const s = await api.finishQuiz(sessionId);
      setSession(s);
      setCurrent(s.questions.length);
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "퀴즈를 끝내지 못했습니다.", "error");
    }
  };

  const title = exam ? "시험" : "퀴즈";
  const back = exam ? "/exam" : "/study";
  if (error) return <div><TopBar title={title} back={back} /><ErrorBox message={error} onRetry={sessionId ? load : undefined} /></div>;
  if (!session) return <div><TopBar title={title} back={back} /><Spinner /></div>;

  const answered = session.questions.filter((q) => q.answered).length;
  // 시험은 모든 문제에 답하거나 직접 제출해야 끝난다 (건너뛴 문제로 돌아갈 수 있게)
  const showResults = !!session.finished_at || (!exam && current >= session.questions.length);

  if (showResults) return <Results session={session} onFinish={finish} onReview={() => nav("/mistakes")} />;

  const nextOpen = (c: number) => {
    const n = session.questions.length;
    for (let k = 1; k <= n; k++) {
      const i = (c + k) % n;
      if (!exam && i <= c) break;
      if (!session.questions[i].answered) return i;
    }
    return exam ? -1 : n;
  };
  const allDone = answered === session.total;
  const idx = Math.min(current, session.questions.length - 1);
  const q = session.questions[idx];
  return (
    <div className="flex flex-col min-h-[calc(100dvh-72px)]">
      <TopBar title={title} back={back}
        actions={<button className="text-sm text-muted px-3 h-10" onClick={() => setConfirmEnd(true)}>{exam ? "제출" : "끝내기"}</button>} />
      <div className="px-4 pt-3 flex items-center gap-3">
        <div className="flex-1"><ProgressBar value={answered / session.total} label={`${title} 진행률`} /></div>
        {remaining != null && (
          <span className={`text-sm tabular-nums inline-flex items-center gap-1 ${remaining <= 60 ? "text-berry font-bold" : "text-muted"}`} role="timer" aria-label="남은 시간">
            <Clock className="size-4" aria-hidden />{Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")}
          </span>
        )}
        <span className="text-sm tabular-nums text-muted">{idx + 1}/{session.total}</span>
      </div>
      {exam && (
        <nav aria-label="문제 번호" className="px-4 pt-3 flex gap-1.5 overflow-x-auto no-scrollbar">
          {session.questions.map((x, i) => (
            <button key={x.index} type="button" onClick={() => setCurrent(i)} aria-current={i === idx ? "step" : undefined}
              aria-label={`${i + 1}번 ${x.answered ? "답함" : "안 품"}`}
              className={`size-8 shrink-0 rounded-lg text-xs tabular-nums border ${i === idx ? "border-leaf-500 ring-2 ring-leaf-100" : "border-line"} ${x.answered ? "bg-leaf-100 text-leaf-700" : "bg-card"}`}>
              {i + 1}
            </button>
          ))}
        </nav>
      )}
      {exam && allDone ? (
        <div className="flex-1 p-4 flex flex-col items-center justify-center gap-3 text-center">
          <CheckCircle2 className="size-10 text-leaf-500" aria-hidden />
          <p className="font-bold">모든 문제에 답했습니다</p>
          <p className="text-sm text-muted">제출하면 정답과 해설, 결과 분석을 볼 수 있습니다.</p>
          <Button className="w-full h-12" onClick={finish}>제출하고 결과 보기</Button>
        </div>
      ) : (
        <QuestionView key={q.index} q={q} sessionId={session.id} exam={exam} onAnswered={replaceQuestion}
          onExpired={load}
          onNext={() => setCurrent((c) => { const n = nextOpen(c); return n === -1 ? c : n; })} />
      )}
      <ConfirmDialog open={confirmEnd} title={exam ? "시험을 제출할까요?" : "퀴즈를 끝낼까요?"} confirmLabel={exam ? "제출" : "끝내기"}
        onConfirm={finish} onCancel={() => setConfirmEnd(false)}
        message={exam
          ? `${session.total}문제 중 ${answered}문제에 답했습니다.${answered < session.total ? ` 안 푼 ${session.total - answered}문제는 오답 없이 '안 품'으로 남습니다.` : ""}`
          : `지금까지 푼 ${answered}문제의 결과는 저장됩니다. 남은 문제는 풀지 않은 것으로 남습니다.`} />
    </div>
  );
}

/** 서버 시각 기준 남은 초. deadline 이 없으면 null. */
function useCountdown(deadline: string | null | undefined, serverNow: string | undefined): number | null {
  const offset = useMemo(() => (serverNow ? new Date(serverNow).getTime() - Date.now() : 0), [serverNow]);
  const calc = useCallback(() => (deadline ? Math.max(0, Math.round((new Date(deadline).getTime() - (Date.now() + offset)) / 1000)) : null), [deadline, offset]);
  const [left, setLeft] = useState<number | null>(calc);
  useEffect(() => {
    setLeft(calc());
    if (!deadline) return;
    const t = setInterval(() => setLeft(calc()), 1000);
    return () => clearInterval(t);
  }, [deadline, calc]);
  return left;
}

function QuestionView({ q, sessionId, exam, onAnswered, onNext, onExpired }: {
  q: QuizQuestion; sessionId: number; exam: boolean; onAnswered: (q: QuizQuestion) => void; onNext: () => void; onExpired: () => void;
}) {
  const { toast, aiEnabled } = useApp();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const shownAt = useRef(Date.now());
  const inputRef = useRef<HTMLInputElement>(null);
  const nextRef = useRef<HTMLButtonElement>(null);
  const r = q.result;

  const submit = useCallback(async (choice?: number) => {
    if (busy || q.answered) return;
    if (q.kind === "input" && !text.trim()) { inputRef.current?.focus(); return; }
    setBusy(true);
    try {
      const res = await api.answerQuiz(sessionId, { index: q.index, ...(q.kind === "mc" ? { choice } : { answer: text }), elapsed_ms: Date.now() - shownAt.current });
      onAnswered(res);
      if (exam) onNext(); // 시험은 채점 결과를 보여 주지 않고 바로 다음 문제로
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "답을 저장하지 못했습니다. 다시 시도해 주세요.", "error");
      if (e instanceof ApiError && exam && e.message.includes("시간")) onExpired();
    } finally {
      setBusy(false);
    }
  }, [busy, q, text, sessionId, onAnswered, toast, exam, onNext, onExpired]);

  useEffect(() => { if (q.answered) nextRef.current?.focus(); else inputRef.current?.focus(); }, [q.answered]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.isComposing) return; // 일본어 IME 변환 중 Enter 는 확정용
      if (q.answered && !exam && e.key === "Enter" && !(e.target instanceof HTMLButtonElement)) { e.preventDefault(); onNext(); return; }
      if (!q.answered && q.kind === "mc" && ["1", "2", "3", "4"].includes(e.key) && !(e.target instanceof HTMLInputElement)) submit(Number(e.key) - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [q, submit, onNext, exam]);

  const p = q.prompt;
  const listen = q.type === "mc_listen" || q.type === "listen_input";

  return (
    <div className="flex-1 p-4 flex flex-col gap-4">
      <p className="text-xs text-muted">{q.type_label}</p>
      <Card className="p-6 text-center min-h-[160px] flex flex-col items-center justify-center gap-2">
        {listen ? <ListenControls text={p.audio_text ?? ""} /> : (
          <>
            {p.lang === "ko" ? <p className="text-2xl font-bold">{p.text}</p>
              : p.style === "sentence" ? <p className="jp text-xl leading-relaxed font-medium" lang="ja">{p.text}</p>
              : <p className="jp text-4xl font-bold" lang="ja">{p.text}</p>}
            {p.reading && p.style !== "sentence" && <p className="jp text-sm text-muted" lang="ja">{p.reading}</p>}
            {p.hint && <p className="text-sm text-muted">{q.type.startsWith("conj_") ? p.hint : `힌트: ${p.hint}`}</p>}
            {p.source === "ai" && <p className="text-[11px] text-muted">AI가 만들고 검증한 문장</p>}
          </>
        )}
        {p.ask && <p className="text-sm text-muted mt-1">{p.ask}</p>}
      </Card>

      {q.kind === "mc" ? (
        <ul className="grid gap-2" aria-label="보기">
          {q.choices?.map((c, i) => {
            const isCorrect = r && r.correct_choice === i;
            const isPicked = r && r.choice === i;
            const cls = !r ? "border-line bg-card hover:bg-leaf-50" : isCorrect ? "border-leaf-500 bg-leaf-50" : isPicked ? "border-berry bg-berry/10" : "border-line bg-card opacity-60";
            return (
              <li key={i}>
                <button type="button" disabled={!!r || busy} onClick={() => submit(i)}
                  className={`w-full min-h-14 rounded-xl border px-4 py-2 flex items-center gap-3 text-left ${cls}`}>
                  <span className="size-6 shrink-0 rounded-full border border-line text-xs flex items-center justify-center text-muted">{i + 1}</span>
                  <span className={`flex-1 ${q.type === "mc_meaning" ? "" : "jp text-lg"}`} lang={q.type === "mc_meaning" ? undefined : "ja"}>{c}</span>
                  {isCorrect && <CheckCircle2 className="size-5 text-leaf-600" aria-label="정답" />}
                  {isPicked && !isCorrect && <XCircle className="size-5 text-berry" aria-label="고른 답(오답)" />}
                </button>
              </li>
            );
          })}
        </ul>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); submit(); }} className="flex gap-2">
          <input ref={inputRef} value={r ? (r.user_answer ?? "") : text} onChange={(e) => setText(e.target.value)} disabled={!!r}
            lang={q.input_lang === "ko" ? "ko" : "ja"} autoComplete="off" autoCapitalize="off" spellCheck={false}
            placeholder={q.input_lang === "ko" ? "한국어 뜻 입력" : q.input_lang === "any" ? "일본어 또는 한국어 뜻" : "일본어 입력 (IME 사용 가능)"}
            className={`${inputCls} ${q.input_lang !== "ko" ? "jp" : ""}`} aria-label="답 입력" />
          {!r && <Button type="submit" loading={busy} className="shrink-0 whitespace-nowrap">확인</Button>}
        </form>
      )}

      {exam && q.answered && <p className="text-sm text-muted text-center">답을 제출한 문제입니다. 정답은 시험이 끝난 뒤 공개됩니다.</p>}
      {exam && !q.answered && (
        <button type="button" className="text-sm text-muted self-center px-3 h-9" onClick={onNext}>건너뛰기 (나중에 풀기)</button>
      )}
      {exam && q.answered && <Button className="w-full h-12" onClick={onNext}>다음 안 푼 문제</Button>}

      {r && <Feedback q={q} aiEnabled={!!aiEnabled} onChanged={onAnswered} />}

      {r && !exam && (
        <div className="mt-auto sticky bottom-16 bg-paper/95 backdrop-blur pt-2 pb-3">
          <Button ref={nextRef} className="w-full h-12" onClick={onNext}>다음 문제 (Enter)</Button>
        </div>
      )}
    </div>
  );
}

function ListenControls({ text }: { text: string }) {
  const { settings, toast } = useApp();
  const [rate, setRate] = useState(settings.tts_rate || 1);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [voice, setVoice] = useState(settings.tts_voice || "");
  const [failed, setFailed] = useState<string | null>(speechSupported() ? null : "이 브라우저는 음성 재생을 지원하지 않습니다.");
  const [reveal, setReveal] = useState(false);
  const [playing, setPlaying] = useState(false);

  const play = useCallback(async () => {
    setPlaying(true);
    try {
      await speakJapanese(text, { rate, voiceURI: voice || undefined });
    } catch (e) {
      const msg = e instanceof Error ? e.message : "음성을 재생하지 못했습니다.";
      setFailed(msg);
      toast(msg, "error");
    } finally {
      setPlaying(false);
    }
  }, [text, rate, voice, toast]);

  useEffect(() => {
    if (!speechSupported()) return;
    loadJapaneseVoices().then((v) => {
      setVoices(v);
      if (!v.length) setFailed("일본어 음성이 설치되어 있지 않습니다. Windows 설정 → 시간 및 언어 → 음성에서 일본어 음성을 추가해 주세요.");
      else play();
    });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="w-full space-y-3">
      <button type="button" onClick={play} disabled={!!failed && !voices.length}
        className="size-20 mx-auto rounded-full bg-leaf-50 text-leaf-600 flex items-center justify-center disabled:opacity-40" aria-label="다시 듣기">
        {playing ? <Loader2 className="size-8 animate-spin" /> : <Volume2 className="size-9" aria-hidden />}
      </button>
      {failed ? (
        <div className="text-sm text-left rounded-xl bg-berry/10 p-3">
          <p className="text-berry">{failed}</p>
          <p className="text-muted mt-1">대신 글자로 보고 풀 수 있어요.</p>
          {reveal ? <p className="jp text-2xl text-ink text-center mt-2" lang="ja">{text}</p> : (
            <button type="button" className="mt-2 inline-flex items-center gap-1 text-leaf-600 font-medium" onClick={() => setReveal(true)}>
              <Eye className="size-4" aria-hidden />글자로 보기
            </button>
          )}
        </div>
      ) : (
        <div className="flex items-center gap-2 text-xs text-muted">
          <label className="flex items-center gap-1 flex-1">속도
            <input type="range" min={0.5} max={1.5} step={0.1} value={rate} onChange={(e) => setRate(Number(e.target.value))} className="flex-1 accent-[var(--color-leaf-500)]" aria-label="재생 속도" />
            <span className="tabular-nums w-8">{rate.toFixed(1)}×</span>
          </label>
          {voices.length > 1 && (
            <select value={voice} onChange={(e) => setVoice(e.target.value)} aria-label="일본어 음성 선택" className="h-8 rounded-lg border border-line bg-card px-2 max-w-[140px]">
              {voices.map((v) => <option key={v.voiceURI} value={v.voiceURI}>{v.name}</option>)}
            </select>
          )}
        </div>
      )}
    </div>
  );
}

function Feedback({ q, aiEnabled, onChanged }: { q: QuizQuestion; aiEnabled: boolean; onChanged: (q: QuizQuestion) => void }) {
  const { toast } = useApp();
  const r = q.result!;
  const [busy, setBusy] = useState<string | null>(null);

  const patch = (changes: Partial<typeof r>) => onChanged({ ...q, result: { ...r, ...changes } });

  const override = async () => {
    setBusy("override");
    try {
      const o = await api.overrideResult(r.result_id, !r.is_correct);
      patch({ is_correct: o.is_correct, manually_overridden: o.manually_overridden, error_type: o.error_type });
      toast(o.is_correct ? "정답으로 인정했습니다. 학습 기록도 고쳤어요." : "오답으로 바꿨습니다.");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "바꾸지 못했습니다.", "error");
    } finally { setBusy(null); }
  };

  const setType = async (t: ErrorType) => {
    const next = r.error_type === t ? null : t;
    try {
      await api.setErrorType(r.result_id, next);
      patch({ error_type: next });
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "오답 유형을 저장하지 못했습니다.", "error");
    }
  };

  const review = async () => {
    setBusy("ai");
    try {
      const a = await api.aiReview(r.result_id);
      patch({ ai_explanation: a.ai_explanation });
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "AI 검토를 받지 못했습니다.", "error");
    } finally { setBusy(null); }
  };

  return (
    <Card className={`p-4 space-y-3 ${r.is_correct ? "border-leaf-300" : "border-berry/40"}`} role="status">
      <p className={`flex items-center gap-2 font-bold ${r.is_correct ? "text-leaf-600" : "text-berry"}`}>
        {r.is_correct ? <CheckCircle2 className="size-5" aria-hidden /> : <XCircle className="size-5" aria-hidden />}
        {r.is_correct ? "정답" : "오답"}{r.manually_overridden && <span className="text-xs font-normal text-muted">(직접 판정)</span>}
      </p>
      {r.word && (
        <div className="flex items-center gap-2">
          <Link to={`/words/${r.word.id}`} className="flex-1 min-w-0">
            <Furigana text={r.word.surface} reading={r.word.hiragana} className="text-2xl font-bold" />
            <p className="text-sm">{r.word.meanings.join(", ")}</p>
          </Link>
          <SpeakButton text={r.word.hiragana || r.word.surface} />
        </div>
      )}
      {!r.is_correct && q.kind === "input" && <p className="text-sm">내 답: <span className="font-medium">{r.user_answer}</span> · 정답: <span className="jp">{r.correct_answer}</span></p>}
      {(r.is_correct || q.kind === "mc") && (q.type.startsWith("conj_") || q.type.startsWith("cloze_")) && (
        <p className="text-sm">정답: <span className="jp font-medium" lang="ja">{r.correct_answer}</span></p>
      )}
      {r.explanation && <p className="text-sm rounded-xl bg-leaf-50 p-3 flex gap-2"><Lightbulb className="size-4 text-leaf-600 shrink-0 mt-0.5" aria-hidden /><span>{r.explanation}</span></p>}
      {r.ai_explanation && <p className="text-sm rounded-xl bg-sky/10 p-3 flex gap-2"><Sparkles className="size-4 text-sky shrink-0 mt-0.5" aria-hidden />{r.ai_explanation}</p>}

      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" className="h-9 text-sm" loading={busy === "override"} onClick={override}>
          {r.is_correct ? "오답으로 처리" : "정답으로 인정"}
        </Button>
        {q.kind === "input" && !q.type.startsWith("conj_") && !r.is_correct && aiEnabled && !r.ai_explanation && (
          <Button variant="secondary" className="h-9 text-sm" loading={busy === "ai"} onClick={review}>
            <Sparkles className="size-4" />AI 검토
          </Button>
        )}
      </div>
      {q.kind === "input" && !q.type.startsWith("conj_") && !r.is_correct && aiEnabled && !r.ai_explanation && (
        <p className="text-[11px] text-muted">AI 검토는 문제·정답·내 답을 Gemini로 보냅니다. 결과는 참고용이며 정답 인정은 직접 정합니다.</p>
      )}

      {!r.is_correct && (
        <div>
          <p className="text-xs text-muted mb-1.5">오답 유형 {r.error_type ? "" : "(골라 두면 오답 노트에서 모아 볼 수 있어요)"}</p>
          <div className="flex flex-wrap gap-1.5">
            {(Object.keys(ERROR_TYPE_LABEL) as ErrorType[]).map((t) => (
              <Chip key={t} active={r.error_type === t} onClick={() => setType(t)}>{ERROR_TYPE_LABEL[t]}</Chip>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}

function Results({ session, onFinish, onReview }: { session: QuizSession; onFinish: () => void; onReview: () => void }) {
  const nav = useNavigate();
  const { toast } = useApp();
  const answered = session.questions.filter((q) => q.result);
  const wrong = answered.filter((q) => q.result && !q.result.is_correct);
  const correct = answered.length - wrong.length;
  const pct = answered.length ? Math.round((correct / answered.length) * 100) : 0;

  useEffect(() => { if (!session.finished_at) onFinish(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const wrongIds = useMemo(() => [...new Set(wrong.map((q) => q.result!.word!.id).filter(Boolean))], [wrong]);

  const restudy = async () => {
    try {
      const { cards } = await api.studyQueue({ mode: "all", word_ids: wrongIds, limit: wrongIds.length, shuffle: true });
      if (!cards.length) { toast("단어를 찾지 못했습니다.", "info"); return; }
      saveFlash({ cards, dirs: cards.map((c) => pickDirection(c, ["jp_ko"], speechSupported())), index: 0, directions: ["jp_ko"],
        counts: { 1: 0, 2: 0, 3: 0, 4: 0 }, requeued: {}, label: "틀린 단어 복습", startedAt: new Date().toISOString() });
      nav("/study/flashcards");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "학습을 시작하지 못했습니다.", "error");
    }
  };

  const exam = session.mode === "exam";
  const unanswered = session.questions.filter((q) => !q.result);
  const examPct = session.total ? Math.round((correct / session.total) * 100) : 0;
  const a = session.analysis;
  return (
    <div>
      <TopBar title={exam ? "시험 결과" : "퀴즈 결과"} back={exam ? "/exam" : "/study"} />
      <div className="p-4 space-y-4">
        <Card className="p-5 text-center">
          <p className="text-sm text-muted">{exam ? "점수 (전체 문제 기준)" : "정답률"}</p>
          <p className="text-4xl font-bold tabular-nums mt-1">{exam ? examPct : pct}{exam ? "점" : "%"}</p>
          <p className="text-sm text-muted mt-1">
            {exam ? `${session.total}문제 중 ${correct}개 정답` : `${answered.length}문제 중 ${correct}개 정답`}
            {unanswered.length > 0 && ` · 안 푼 문제 ${unanswered.length}개`}
            {exam && a?.duration_sec != null && ` · ${formatDuration(a.duration_sec)}`}
          </p>
        </Card>
        {exam && a && (
          <Card className="p-4">
            <h2 className="font-bold text-sm mb-2">결과 분석</h2>
            <table className="w-full text-sm">
              <caption className="sr-only">문제 유형·품사별 정답 수</caption>
              <thead><tr className="text-xs text-muted text-left"><th className="font-normal py-1">구분</th><th className="font-normal text-right">정답/문제</th><th className="font-normal text-right w-14">정답률</th></tr></thead>
              <tbody>
                {[...a.by_type.map((t) => ({ key: t.type, name: t.label, ...t })), ...(a.by_pos.length > 1 ? a.by_pos.map((p) => ({ key: `pos-${p.pos}`, name: `품사: ${POS_LABEL[p.pos] ?? (p.pos || "미상")}`, ...p })) : [])].map((row) => (
                  <tr key={row.key} className="border-t border-line">
                    <td className="py-1.5">{row.name}</td>
                    <td className="text-right tabular-nums">{row.correct}/{row.total}</td>
                    <td className="text-right tabular-nums">{row.total ? Math.round((row.correct / row.total) * 100) : 0}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-[11px] text-muted mt-2">안 푼 문제는 정답 수에 넣지 않습니다. 시험 결과도 학습 기록(숙련도·복습 일정)에 반영됩니다. 활용 문제는 제외.</p>
          </Card>
        )}
        {wrong.length > 0 && (
          <div className="grid grid-cols-2 gap-2">
            <Button onClick={restudy}>틀린 단어 플래시카드</Button>
            <Button variant="secondary" onClick={onReview}>오답 노트</Button>
          </div>
        )}
        <ul className="space-y-2">
          {(exam ? session.questions : answered).map((q) => <ResultRow key={q.index} q={q} detailed={exam} />)}
        </ul>
        <Button variant="ghost" className="w-full" onClick={() => nav("/study")}>학습 센터로</Button>
      </div>
    </div>
  );
}

function ResultRow({ q, detailed }: { q: QuizQuestion; detailed: boolean }) {
  const [open, setOpen] = useState(false);
  const r = q.result;
  const explanation = r?.explanation ?? q.reveal?.explanation;
  const title = r?.word?.surface ?? (q.prompt.style === "sentence" || q.type.startsWith("conj_") ? q.prompt.text : q.prompt.text ?? q.prompt.audio_text);
  return (
    <li>
      <Card className="p-3">
        <button type="button" className="w-full flex items-center gap-3 text-left" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          {!r ? <MinusCircle className="size-5 text-muted shrink-0" aria-label="안 품" />
            : r.is_correct ? <CheckCircle2 className="size-5 text-leaf-600 shrink-0" aria-label="정답" />
            : <XCircle className="size-5 text-berry shrink-0" aria-label="오답" />}
          <div className="flex-1 min-w-0">
            <p className="jp font-medium truncate" lang="ja">{title}</p>
            <p className="text-xs text-muted truncate">
              {q.type_label} · 정답 {r ? r.correct_answer : q.reveal?.answer}
              {r && !r.is_correct && r.user_answer ? ` · 내 답 ${r.user_answer}` : ""}{!r ? " · 안 품" : ""}
            </p>
          </div>
          {(detailed || explanation) && <span className="text-xs text-leaf-600 shrink-0">{open ? "접기" : "해설"}</span>}
        </button>
        {open && (
          <div className="mt-2 pt-2 border-t border-line text-sm space-y-1">
            {q.prompt.ask && <p className="text-muted">{q.prompt.text} — {q.prompt.ask}</p>}
            {explanation ? <p>{explanation}</p> : <p className="text-muted">저장된 해설이 없습니다.</p>}
            {r?.ai_explanation && <p className="text-sky">{r.ai_explanation}</p>}
          </div>
        )}
      </Card>
    </li>
  );
}
