import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BookOpenText, ChevronRight, Sparkles } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { ReadingSummary, ReadingTopic, Wordbook } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, Chip, EmptyState, ErrorBox, Field, Spinner, inputCls } from "../components/ui";
import { useApp } from "../lib/AppContext";
import { formatDate } from "../lib/labels";

const LEVELS = ["N5", "N4", "N3", "N2", "N1"];
const LENGTHS = [["short", "짧게 (약 200자)"], ["medium", "보통 (약 400자)"], ["long", "길게 (약 700자)"]] as const;

/** AI 독해 — 지문 만들기 설정과 저장된 지문 목록. */
export default function ReadingPage() {
  const nav = useNavigate();
  const { toast } = useApp();
  const [items, setItems] = useState<ReadingSummary[] | null>(null);
  const [topics, setTopics] = useState<Record<ReadingTopic, string> | null>(null);
  const [ai, setAi] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wordbooks, setWordbooks] = useState<Wordbook[]>([]);
  const [level, setLevel] = useState("N4");
  const [length, setLength] = useState<"short" | "medium" | "long">("short");
  const [topic, setTopic] = useState<ReadingTopic>("daily");
  const [count, setCount] = useState(5);
  const [wordbook, setWordbook] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => {
    setError(null);
    api.readings().then((r) => { setItems(r.items); setTopics(r.topics); setAi(r.ai_available); })
      .catch((e) => setError(e instanceof ApiError ? e.message : "지문을 불러오지 못했습니다."));
  };
  useEffect(() => { load(); api.wordbooks().then(setWordbooks).catch(() => undefined); }, []);

  const create = async () => {
    setBusy(true);
    try {
      const v = await api.createReading({ level, length, topic, word_count: count, wordbook_id: wordbook });
      if (v.report && v.report.requested > v.report.used) toast(`요청한 단어 ${v.report.requested}개 중 ${v.report.used}개가 지문에 들어갔습니다.`, "info");
      nav(`/reading/${v.id}`);
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "지문을 만들지 못했습니다.", "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <TopBar title="AI 독해" back="/study" />
      <div className="p-4 space-y-5">
        {error ? <ErrorBox message={error} onRetry={load} /> : !items ? <Spinner /> : (
          <>
            {ai ? (
              <Card className="p-4 space-y-4">
                <h2 className="font-bold flex items-center gap-1.5"><Sparkles className="size-4 text-sky" aria-hidden />새 지문 만들기</h2>
                <Field label="JLPT 수준 (추정)">
                  <div className="flex flex-wrap gap-2">{LEVELS.map((l) => <Chip key={l} active={level === l} onClick={() => setLevel(l)}>{l}</Chip>)}</div>
                </Field>
                <Field label="길이">
                  <div className="flex flex-wrap gap-2">{LENGTHS.map(([v, l]) => <Chip key={v} active={length === v} onClick={() => setLength(v)}>{l}</Chip>)}</div>
                </Field>
                <Field label="주제">
                  <div className="flex flex-wrap gap-2">
                    {topics && (Object.entries(topics) as [ReadingTopic, string][]).map(([v, l]) => <Chip key={v} active={topic === v} onClick={() => setTopic(v)}>{l}</Chip>)}
                  </div>
                </Field>
                <Field label={`포함할 내 단어 수: ${count}개`} hint="복습 필요·학습 중·자주 틀린 단어를 먼저 넣습니다.">
                  <input type="range" min={0} max={10} value={count} onChange={(e) => setCount(Number(e.target.value))}
                    className="w-full accent-[var(--color-leaf-500)]" aria-label="포함할 단어 수" />
                </Field>
                <Field label="단어장">
                  <select className={inputCls} value={wordbook ?? ""} onChange={(e) => setWordbook(e.target.value ? Number(e.target.value) : null)}>
                    <option value="">전체 단어</option>
                    {wordbooks.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.word_count})</option>)}
                  </select>
                </Field>
                <Button className="w-full" loading={busy} onClick={create}>{busy ? "지문 만드는 중…" : "지문 만들기"}</Button>
                <p className="text-[11px] text-muted">조건과 고른 단어(표기·읽기·뜻)를 Gemini로 보냅니다. 지문·번역·문제는 AI가 만든 것이라 틀릴 수 있습니다. 후리가나와 단어 연결은 형태소 분석으로 만듭니다.</p>
              </Card>
            ) : (
              <div className="rounded-xl bg-line/40 p-3 text-sm">AI 기능이 꺼져 있어 새 지문을 만들 수 없습니다. 저장된 지문은 계속 볼 수 있습니다.</div>
            )}

            <section className="space-y-2" aria-label="저장된 지문">
              <h2 className="font-bold">저장된 지문</h2>
              {!items.length ? (
                <EmptyState icon={<BookOpenText className="size-6" />} title="저장된 지문이 없습니다" description={ai ? "위에서 첫 지문을 만들어 보세요." : undefined} />
              ) : (
                <ul className="space-y-2">
                  {items.map((p) => (
                    <li key={p.id}>
                      <Link to={`/reading/${p.id}`}>
                        <Card className="p-3 flex items-center gap-3 hover:bg-leaf-50">
                          <div className="flex-1 min-w-0">
                            <p className="font-medium jp truncate" lang="ja">{p.title}</p>
                            <p className="text-xs text-muted truncate">{p.level} · {p.topic_label} · {p.chars}자 · 내 단어 {p.word_count}개 · {formatDate(p.created_at)}{p.last_read_at ? "" : " · 안 읽음"}</p>
                          </div>
                          <ChevronRight className="size-5 text-muted" aria-hidden />
                        </Card>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}
      </div>
    </div>
  );
}
