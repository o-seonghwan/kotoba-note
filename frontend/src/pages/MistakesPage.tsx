import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertTriangle, CheckCircle2, NotebookPen, Sparkles, XCircle } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { ErrorType, MistakeItem } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, Chip, EmptyState, ErrorBox, Spinner } from "../components/ui";
import { Furigana, StatusBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { formatDate } from "../lib/labels";
import { speechSupported } from "../lib/speech";
import { ERROR_TYPE_LABEL, pickDirection, saveFlash } from "../lib/study";

type Filter = "all" | "weak" | "none" | ErrorType;

/** 오답 노트 — 퀴즈에서 틀린 단어가 자동으로 모인다. 오답 유형은 확실한 경우만 자동, 나머지는 직접 고른다. */
export default function MistakesPage() {
  const nav = useNavigate();
  const { toast, aiEnabled } = useApp();
  const [items, setItems] = useState<MistakeItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [busy, setBusy] = useState<string | null>(null);

  const load = () => {
    setError(null);
    const params = filter === "all" ? {} : filter === "weak" ? { weak_only: true } : filter === "none" ? { unclassified: true } : { error_type: filter };
    api.mistakes(params).then(setItems).catch((e) => setError(e instanceof ApiError ? e.message : "오답 노트를 불러오지 못했습니다."));
  };
  useEffect(load, [filter]); // eslint-disable-line react-hooks/exhaustive-deps

  const update = (wordId: number, latest: Partial<MistakeItem["latest"]>) =>
    setItems((xs) => xs?.map((x) => (x.word.id === wordId ? { ...x, latest: { ...x.latest, ...latest } } : x)) ?? null);

  const setType = async (m: MistakeItem, t: ErrorType) => {
    const next = m.latest.error_type === t ? null : t;
    try {
      await api.setErrorType(m.latest.result_id, next);
      update(m.word.id, { error_type: next });
    } catch (e) { toast(e instanceof ApiError ? e.message : "저장하지 못했습니다.", "error"); }
  };

  const explain = async (m: MistakeItem) => {
    setBusy(`ai-${m.word.id}`);
    try {
      const a = await api.aiReview(m.latest.result_id);
      update(m.word.id, { ai_explanation: a.ai_explanation });
    } catch (e) { toast(e instanceof ApiError ? e.message : "AI 설명을 받지 못했습니다.", "error"); }
    finally { setBusy(null); }
  };

  const restudy = async (ids: number[], kind: "flash" | "quiz", key: string) => {
    setBusy(key);
    try {
      if (kind === "flash") {
        const { cards } = await api.studyQueue({ mode: "all", word_ids: ids, limit: Math.min(ids.length, 200), shuffle: true });
        saveFlash({ cards, dirs: cards.map((c) => pickDirection(c, ["jp_ko", "ko_jp"], speechSupported())), index: 0, directions: ["jp_ko", "ko_jp"],
          counts: { 1: 0, 2: 0, 3: 0, 4: 0 }, requeued: {}, label: "오답 다시 학습", startedAt: new Date().toISOString() });
        nav("/study/flashcards");
      } else {
        const q = await api.createQuiz({ mode: "all", word_ids: ids, limit: Math.min(ids.length, 200), shuffle: true }, ["mc_meaning", "in_meaning", "in_reading"]);
        nav(`/study/quiz?session=${q.id}`);
      }
    } catch (e) { toast(e instanceof ApiError ? e.message : "학습을 시작하지 못했습니다.", "error"); }
    finally { setBusy(null); }
  };

  const FILTERS: { value: Filter; label: string }[] = [
    { value: "all", label: "전체" }, { value: "weak", label: "취약 단어" }, { value: "none", label: "유형 미분류" },
    ...(Object.keys(ERROR_TYPE_LABEL) as ErrorType[]).map((t) => ({ value: t as Filter, label: ERROR_TYPE_LABEL[t] })),
  ];

  return (
    <div>
      <TopBar title="오답 노트" back="/study" />
      <div className="p-4 space-y-3">
        <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1 -mx-4 px-4">
          {FILTERS.map((f) => <Chip key={f.value} active={filter === f.value} onClick={() => setFilter(f.value)}>{f.label}</Chip>)}
        </div>
        {filter === "weak" && <p className="text-xs text-muted">취약 단어: 오답 2회 이상이면서 최근 정답률 70% 미만, 또는 오답 4회 이상이면서 85% 미만</p>}

        {error ? <ErrorBox message={error} onRetry={load} /> : items === null ? <Spinner /> : items.length === 0 ? (
          <EmptyState icon={<NotebookPen className="size-6" />} title={filter === "all" ? "아직 틀린 단어가 없어요" : "해당하는 단어가 없어요"}
            description={filter === "all" ? "퀴즈에서 틀린 단어가 여기에 자동으로 모입니다." : undefined} />
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2">
              <Button loading={busy === "all-flash"} onClick={() => restudy(items.map((m) => m.word.id), "flash", "all-flash")}>모두 플래시카드</Button>
              <Button variant="secondary" loading={busy === "all-quiz"} onClick={() => restudy(items.map((m) => m.word.id), "quiz", "all-quiz")}>모두 퀴즈</Button>
            </div>
            <ul className="space-y-2">
              {items.map((m) => (
                <li key={m.word.id}>
                  <Card className="p-3 space-y-2">
                    <div className="flex items-start gap-2">
                      <Link to={`/words/${m.word.id}`} className="flex-1 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <Furigana text={m.word.surface} reading={m.word.hiragana} className="text-xl font-bold" />
                          <StatusBadge status={m.word.status} />
                          {m.weak && <span className="inline-flex items-center gap-0.5 text-xs text-berry"><AlertTriangle className="size-3.5" aria-hidden />취약</span>}
                        </div>
                        <p className="text-sm truncate">{m.word.meanings.join(", ")}</p>
                      </Link>
                      <div className="text-right text-xs text-muted shrink-0">
                        <p>누적 오답 <span className="font-bold text-berry">{m.wrong_count}</span></p>
                        <p>{formatDate(m.last_wrong_at)}</p>
                      </div>
                    </div>

                    <div className="text-sm bg-paper rounded-xl p-2.5 space-y-0.5">
                      <p className="text-xs text-muted">{m.latest.type_label}</p>
                      <p>문제: <span className="jp" lang="ja">{m.latest.prompt}</span></p>
                      <p>내 답: <span className="text-berry">{m.latest.user_answer || "-"}</span> · 정답: <span className="jp" lang="ja">{m.latest.correct_answer}</span></p>
                    </div>

                    <div className="flex items-center gap-1 text-xs text-muted" aria-label="최근 결과">
                      최근 결과
                      {m.recent_results.map((ok, i) => ok
                        ? <CheckCircle2 key={i} className="size-4 text-leaf-600" aria-label="정답" />
                        : <XCircle key={i} className="size-4 text-berry" aria-label="오답" />)}
                    </div>

                    <div className="flex flex-wrap gap-1.5" aria-label="오답 유형">
                      {(Object.keys(ERROR_TYPE_LABEL) as ErrorType[]).map((t) => (
                        <Chip key={t} active={m.latest.error_type === t} onClick={() => setType(m, t)}>{ERROR_TYPE_LABEL[t]}</Chip>
                      ))}
                    </div>

                    {m.latest.ai_explanation && (
                      <p className="text-sm rounded-xl bg-sky/10 p-2.5 flex gap-2"><Sparkles className="size-4 text-sky shrink-0 mt-0.5" aria-hidden />{m.latest.ai_explanation}</p>
                    )}

                    <div className="flex gap-2">
                      <Button variant="secondary" className="h-9 text-sm flex-1" loading={busy === `f-${m.word.id}`}
                        onClick={() => restudy([m.word.id], "flash", `f-${m.word.id}`)}>다시 학습하기</Button>
                      {aiEnabled && !m.latest.ai_explanation && !m.latest.question_type.startsWith("mc_") && (
                        <Button variant="ghost" className="h-9 text-sm" loading={busy === `ai-${m.word.id}`} onClick={() => explain(m)}>
                          <Sparkles className="size-4" />AI 설명
                        </Button>
                      )}
                    </div>
                  </Card>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
