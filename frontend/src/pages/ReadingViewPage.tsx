import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CheckCircle2, Languages, Square, Trash2, Volume2, XCircle } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { ReadingToken, ReadingView, Status } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, ConfirmDialog, ErrorBox, IconButton, Sheet, Spinner, inputCls } from "../components/ui";
import { SpeakButton, StatusBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { alignFurigana } from "../lib/kana";
import { POS_LABEL } from "../lib/labels";
import { speakJapanese, speechSupported } from "../lib/speech";

const CLICKABLE = new Set(["noun", "verb", "i_adj", "na_adj", "adverb", "proper_noun", "pronoun", "interjection", "conjunction", "prenominal"]);
const HIGHLIGHT: Record<Status, string> = {
  unlearned: "decoration-line", started: "decoration-sky", learning: "decoration-sun",
  review_needed: "decoration-berry", mastered: "decoration-leaf-500",
};

/** 독해 지문 보기 — 후리가나·번역 토글, 읽어 주기, 단어 눌러 뜻 보기·저장, 내 단어 강조, 이해·빈칸 문제. */
export default function ReadingViewPage() {
  const { id } = useParams();
  const pid = Number(id);
  const nav = useNavigate();
  const { settings, toast } = useApp();
  const [v, setV] = useState<ReadingView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [furigana, setFurigana] = useState(settings.show_furigana);
  const [translation, setTranslation] = useState(false);
  const [highlight, setHighlight] = useState(true);
  const [picked, setPicked] = useState<{ tok: ReadingToken; line: string } | null>(null);
  const [speaking, setSpeaking] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const load = useCallback(() => {
    setError(null);
    api.getReading(pid).then(setV).catch((e) => setError(e instanceof ApiError ? e.message : "지문을 불러오지 못했습니다."));
  }, [pid]);
  useEffect(load, [load]);
  useEffect(() => () => { if (speechSupported()) window.speechSynthesis.cancel(); }, []);

  // 토큰을 줄 단위로 (단어를 누르면 그 줄을 출처 문맥으로 저장)
  const lines = useMemo(() => {
    const out: ReadingToken[][] = [[]];
    for (const t of v?.tokens ?? []) {
      if (t.s === "\n") out.push([]);
      else out[out.length - 1].push(t);
    }
    return out;
  }, [v]);

  const speak = async () => {
    if (!v) return;
    if (speaking) { window.speechSynthesis.cancel(); setSpeaking(false); return; }
    setSpeaking(true);
    try { await speakJapanese(v.body.replace(/\n/g, "。"), { rate: settings.tts_rate, voiceURI: settings.tts_voice || undefined }); }
    catch (e) { toast(e instanceof Error ? e.message : "음성을 재생하지 못했습니다.", "error"); }
    finally { setSpeaking(false); }
  };

  const remove = async () => {
    try { await api.deleteReading(pid); toast("지문을 삭제했습니다. 저장한 단어는 단어장에 남아 있습니다."); nav("/reading"); }
    catch (e) { toast(e instanceof ApiError ? e.message : "삭제하지 못했습니다.", "error"); }
  };

  if (error) return <div><TopBar title="독해" back="/reading" /><ErrorBox message={error} onRetry={load} /></div>;
  if (!v) return <div><TopBar title="독해" back="/reading" /><Spinner /></div>;
  const targets = new Set(v.target_word_ids);

  return (
    <div>
      <TopBar title={<span className="jp" lang="ja">{v.title}</span>} back="/reading"
        actions={<IconButton label="지문 삭제" onClick={() => setConfirmDelete(true)}><Trash2 className="size-5" /></IconButton>} />
      <div className="p-4 space-y-4">
        <p className="text-xs text-muted">{v.level} (추정) · {v.topic_label} · AI가 만든 지문</p>
        <div className="flex flex-wrap gap-2" role="group" aria-label="보기 설정">
          <Toggle on={furigana} onClick={() => setFurigana((x) => !x)}>후리가나</Toggle>
          <Toggle on={translation} onClick={() => setTranslation((x) => !x)}><Languages className="size-4" aria-hidden />번역</Toggle>
          <Toggle on={highlight} onClick={() => setHighlight((x) => !x)}>내 단어 강조</Toggle>
          <Toggle on={speaking} onClick={speak}>{speaking ? <Square className="size-4" aria-hidden /> : <Volume2 className="size-4" aria-hidden />}{speaking ? "멈추기" : "읽어 주기"}</Toggle>
        </div>

        <Card className="p-4 space-y-3">
          {lines.map((line, i) => (
            <p key={i} className="jp text-lg leading-[2.4]" lang="ja">
              {line.map((t, j) => {
                const text = furigana && t.r
                  ? alignFurigana(t.s, t.r).map((s, k) => (s.ruby ? <ruby key={k}>{s.text}<rt className="text-[10px]">{s.ruby}</rt></ruby> : <span key={k}>{s.text}</span>))
                  : t.s;
                if (!t.p || !CLICKABLE.has(t.p)) return <span key={j}>{text}</span>;
                const w = t.w ? v.words[String(t.w)] : undefined;
                const mark = highlight && w ? `underline decoration-2 underline-offset-[6px] ${HIGHLIGHT[w.status]} ${targets.has(w.id) ? "bg-sun/15 rounded" : ""}` : "";
                return (
                  <button key={j} type="button" className={`hover:bg-leaf-50 rounded ${mark}`} onClick={() => setPicked({ tok: t, line: line.map((x) => x.s).join("") })}>
                    {text}
                  </button>
                );
              })}
            </p>
          ))}
          {highlight && <p className="text-[11px] text-muted">밑줄: 단어장에 있는 단어 (색 = 숙련도) · 노란 배경: 이번 지문의 학습 단어 · 단어를 누르면 뜻을 볼 수 있어요</p>}
        </Card>

        {translation && v.translation && (
          <Card className="p-4 text-sm leading-relaxed whitespace-pre-line"><p className="text-xs text-muted mb-1">번역 (AI)</p>{v.translation}</Card>
        )}

        {v.comprehension.length > 0 && (
          <section className="space-y-2" aria-label="내용 이해 문제">
            <h2 className="font-bold">내용 이해</h2>
            {v.comprehension.map((q, i) => <McQuestion key={i} n={i + 1} question={q.question} choices={q.choices} answer={q.answer} explanation={q.explanation} />)}
          </section>
        )}
        {v.cloze.length > 0 && (
          <section className="space-y-2" aria-label="빈칸 문제">
            <h2 className="font-bold">빈칸 채우기</h2>
            {v.cloze.map((q, i) => <McQuestion key={i} n={i + 1} question={q.sentence} choices={q.choices} answer={q.answer} explanation={q.explanation} ja />)}
          </section>
        )}
      </div>

      <WordSheet view={v} picked={picked} onClose={() => setPicked(null)} onSaved={() => { setPicked(null); load(); }} />
      <ConfirmDialog open={confirmDelete} title="지문을 삭제할까요?" danger confirmLabel="삭제" onConfirm={remove} onCancel={() => setConfirmDelete(false)}
        message="지문과 문제가 삭제되고 되돌릴 수 없습니다. 이 지문에서 저장한 단어는 단어장에 그대로 남습니다." />
    </div>
  );
}

function Toggle({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick}
      className={`h-9 px-3 rounded-full border text-sm inline-flex items-center gap-1 ${on ? "border-leaf-500 bg-leaf-50 text-leaf-700" : "border-line bg-card"}`}>
      {children}
    </button>
  );
}

function McQuestion({ n, question, choices, answer, explanation, ja }: { n: number; question: string; choices: string[]; answer: number; explanation: string; ja?: boolean }) {
  const [pick, setPick] = useState<number | null>(null);
  return (
    <Card className="p-3 space-y-2">
      <p className={ja ? "jp" : "font-medium"} lang={ja ? "ja" : undefined}>{n}. {question}</p>
      <div className="grid gap-1.5">
        {choices.map((c, i) => {
          const done = pick !== null;
          const cls = !done ? "border-line" : i === answer ? "border-leaf-500 bg-leaf-50" : i === pick ? "border-berry bg-berry/10" : "border-line opacity-60";
          return (
            <button key={i} type="button" disabled={done} onClick={() => setPick(i)}
              className={`min-h-11 rounded-xl border px-3 text-left flex items-center gap-2 ${cls}`}>
              <span className={`flex-1 ${ja ? "jp" : ""}`} lang={ja ? "ja" : undefined}>{c}</span>
              {done && i === answer && <CheckCircle2 className="size-4 text-leaf-600" aria-label="정답" />}
              {done && i === pick && i !== answer && <XCircle className="size-4 text-berry" aria-label="고른 답(오답)" />}
            </button>
          );
        })}
      </div>
      {pick !== null && (
        <p className="text-sm"><span className={pick === answer ? "text-leaf-600 font-bold" : "text-berry font-bold"}>{pick === answer ? "정답" : "오답"}</span>
          {explanation && <span className="text-muted"> · {explanation}</span>}</p>
      )}
    </Card>
  );
}

function WordSheet({ view, picked, onClose, onSaved }: { view: ReadingView; picked: { tok: ReadingToken; line: string } | null; onClose: () => void; onSaved: () => void }) {
  const { toast } = useApp();
  const [meaning, setMeaning] = useState("");
  const [busy, setBusy] = useState(false);
  const tok = picked?.tok;
  const lemma = tok?.l || tok?.s || "";
  const gloss = view.glossary[lemma] ?? (tok ? view.glossary[tok.s] : undefined);
  const w = tok?.w ? view.words[String(tok.w)] : undefined;
  useEffect(() => setMeaning(""), [picked]);

  const save = async (useGloss: boolean) => {
    if (!tok) return;
    setBusy(true);
    try {
      const r = await api.saveReadingWord(view.id, {
        lemma, reading: gloss?.reading || (lemma === tok.s ? tok.r : null) || null, pos: tok.p ?? null,
        meaning: useGloss ? gloss?.meaning : meaning.trim() || null, meaning_origin: useGloss ? "ai" : "user", context: picked?.line,
      });
      toast(r.created ? `'${r.surface}'을(를) 단어장에 저장했습니다.` : `'${r.surface}'은(는) 이미 단어장에 있어 출처만 연결했습니다.`);
      onSaved();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "저장하지 못했습니다.", "error");
    } finally { setBusy(false); }
  };

  return (
    <Sheet open={!!picked} onClose={onClose} title="단어">
      {tok && (
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <div className="flex-1">
              <p className="jp text-2xl font-bold" lang="ja">{lemma}</p>
              <p className="text-sm text-muted">
                {lemma !== tok.s && <span className="jp" lang="ja">지문 속 형태: {tok.s} · </span>}
                {(gloss?.reading || tok.r) && <span className="jp" lang="ja">{gloss?.reading || tok.r} · </span>}
                {tok.p ? POS_LABEL[tok.p] ?? tok.p : ""}
              </p>
            </div>
            <SpeakButton text={gloss?.reading || lemma} />
          </div>
          {w ? (
            <Card className="p-3 space-y-1">
              <div className="flex items-center gap-2"><span className="text-sm font-medium flex-1">내 단어장</span><StatusBadge status={w.status} /></div>
              <p>{w.meanings.join(", ") || "뜻 없음"}</p>
              <Link to={`/words/${w.id}`} className="text-sm text-leaf-600 underline">단어 상세 보기</Link>
            </Card>
          ) : (
            <>
              {gloss ? (
                <Card className="p-3">
                  <p className="text-xs text-muted">이 지문에서의 뜻 (AI)</p>
                  <p className="font-medium">{gloss.meaning}</p>
                  <Button className="w-full mt-2" loading={busy} onClick={() => save(true)}>이 뜻으로 단어장에 저장</Button>
                </Card>
              ) : <p className="text-sm text-muted">이 단어의 뜻 정보가 없습니다. 뜻을 직접 입력해 저장할 수 있어요.</p>}
              <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); save(false); }}>
                <input className={inputCls} placeholder="뜻 직접 입력 (비워도 저장 가능)" value={meaning} onChange={(e) => setMeaning(e.target.value)} aria-label="뜻 직접 입력" />
                <Button type="submit" variant="secondary" loading={busy} className="shrink-0 whitespace-nowrap">저장</Button>
              </form>
            </>
          )}
        </div>
      )}
    </Sheet>
  );
}
