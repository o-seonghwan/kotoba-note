import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Pencil, Star, Trash2 } from "lucide-react";
import { api } from "../api/client";
import type { WordDetail } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Card, ConfirmDialog, ErrorBox, IconButton, Spinner } from "../components/ui";
import { Furigana, JlptBadge, OriginBadge, SpeakButton, StatusBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { POS_LABEL, RELATION_LABEL, SOURCE_KIND_LABEL, VERB_GROUP_LABEL, formatDate } from "../lib/labels";

export default function WordDetailPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { toast } = useApp();
  const [word, setWord] = useState<WordDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    api.getWord(Number(id)).then(setWord).catch((e) => setError(e.message));
  }, [id]);

  if (error) return <><TopBar title="단어" back="/words" /><ErrorBox message={error} /></>;
  if (!word) return <><TopBar title="단어" back="/words" /><Spinner /></>;

  const toggleFav = async () => {
    try { setWord(await api.updateWord(word.id, { favorite: !word.favorite })); }
    catch (e) { toast(e instanceof Error ? e.message : "저장하지 못했습니다.", "error"); }
  };
  const remove = async () => {
    setDeleting(true);
    try {
      await api.deleteWord(word.id);
      toast("단어를 삭제했습니다.");
      nav("/words", { replace: true });
    } catch (e) {
      toast(e instanceof Error ? e.message : "삭제하지 못했습니다.", "error");
      setDeleting(false);
    }
  };
  const fo = word.field_origins;
  const total = word.correct_count + word.wrong_count;

  return (
    <div>
      <TopBar title="단어 상세" back="/words" actions={<>
        <IconButton label={word.favorite ? "즐겨찾기 해제" : "즐겨찾기"} onClick={toggleFav}>
          <Star className={`size-5 ${word.favorite ? "fill-sun text-sun" : ""}`} />
        </IconButton>
        <IconButton label="수정" onClick={() => nav(`/words/${word.id}/edit`)}><Pencil className="size-5" /></IconButton>
        <IconButton label="삭제" onClick={() => setConfirm(true)}><Trash2 className="size-5 text-berry" /></IconButton>
      </>} />

      <div className="p-4 space-y-3">
        <Card className="p-5 text-center">
          <div className="flex items-center justify-center gap-1">
            <Furigana text={word.surface} reading={word.hiragana} className="text-4xl font-medium leading-loose" />
            <SpeakButton text={word.lemma || word.surface} />
          </div>
          <p className="jp text-muted">{word.hiragana}{word.katakana && word.katakana !== word.surface ? ` · ${word.katakana}` : ""}</p>
          {word.lemma !== word.surface && <p className="text-sm mt-1">기본형 <span className="jp">{word.lemma}</span></p>}
          <div className="flex justify-center flex-wrap gap-1.5 mt-3">
            <StatusBadge status={word.status} />
            <JlptBadge level={word.jlpt_level} />
            {word.pos && <span className="text-xs rounded-full bg-line/60 px-2 h-6 inline-flex items-center">{POS_LABEL[word.pos] ?? word.pos}</span>}
            {word.verb_group && <span className="text-xs rounded-full bg-line/60 px-2 h-6 inline-flex items-center">{VERB_GROUP_LABEL[word.verb_group]}</span>}
          </div>
          <div className="flex justify-center gap-1 mt-2">
            {(["hiragana", "pos", "jlpt_level"] as const).map((k) => fo[k] && fo[k] !== "user" ? (
              <span key={k} className="text-[11px] text-muted inline-flex items-center gap-1">{k === "hiragana" ? "읽기" : k === "pos" ? "품사" : "JLPT"}<OriginBadge origin={fo[k]} /></span>
            ) : null)}
          </div>
        </Card>

        <Section title="뜻">
          {word.meaning_details.length ? (
            <ol className="space-y-1.5 list-decimal list-inside">
              {word.meaning_details.map((m) => (
                <li key={m.id} className="text-[17px]">{m.meaning} <OriginBadge origin={m.origin} />{m.note && <span className="block text-sm text-muted ml-5">{m.note}</span>}</li>
              ))}
            </ol>
          ) : <p className="text-sm text-muted">아직 뜻이 없습니다. 수정 화면에서 추가할 수 있습니다.</p>}
        </Section>

        {word.examples.length > 0 && (
          <Section title="예문">
            <ul className="space-y-3">
              {word.examples.map((e) => (
                <li key={e.id}>
                  <div className="flex items-start gap-1">
                    <p className="jp text-[17px] flex-1" lang="ja"><span className="jp-scale">{e.sentence}</span></p>
                    <SpeakButton text={e.sentence} size="sm" />
                  </div>
                  {e.translation && <p className="text-sm text-muted">{e.translation}</p>}
                  <OriginBadge origin={e.origin} />
                </li>
              ))}
            </ul>
          </Section>
        )}

        {word.relations.length > 0 && (
          <Section title="관련 단어">
            <ul className="space-y-1.5">
              {word.relations.map((r) => (
                <li key={r.id} className="text-sm flex items-center gap-2">
                  <span className="text-xs text-muted w-16">{RELATION_LABEL[r.relation_type]}</span>
                  {r.target_word_id ? <button className="jp text-leaf-600 underline" onClick={() => nav(`/words/${r.target_word_id}`)}>{r.target_text}</button> : <span className="jp">{r.target_text}</span>}
                  {r.note && <span className="text-muted">— {r.note}</span>}
                </li>
              ))}
            </ul>
          </Section>
        )}

        {word.conjugations.length > 0 && (
          <Section title="활용형">
            <ul className="grid grid-cols-2 gap-1.5 text-sm">
              {word.conjugations.map((c) => <li key={c.form_type}><span className="text-muted mr-1">{c.form_type}</span><span className="jp">{c.form}</span></li>)}
            </ul>
          </Section>
        )}

        <Section title="학습 기록">
          <dl className="grid grid-cols-3 gap-3 text-center">
            <Stat label="학습 횟수" value={word.study_count} />
            <Stat label="정답률" value={total ? `${Math.round((word.correct_count / total) * 100)}%` : "-"} />
            <Stat label="연속 정답" value={word.streak} />
            <Stat label="정답" value={word.correct_count} />
            <Stat label="오답" value={word.wrong_count} />
            <Stat label="숙련도" value={`${Math.round(word.proficiency)}`} />
          </dl>
          <div className="text-sm text-muted mt-3 space-y-0.5">
            <p>마지막 학습: {formatDate(word.last_studied_at)}</p>
            <p>다음 복습: {formatDate(word.review.due)}{word.review.reps > 0 && ` (간격 ${word.review.interval_days.toFixed(1)}일)`}</p>
          </div>
        </Section>

        <Section title="출처·태그">
          <div className="flex flex-wrap gap-1.5">
            {word.sources.map((s) => {
              const kind = SOURCE_KIND_LABEL[s.kind] ?? s.kind;
              const ctx = word.source_contexts?.[String(s.id)];
              return <span key={s.id} className="text-xs rounded-full bg-line/60 px-2 py-1">{s.title.startsWith(kind) ? s.title : `${kind} · ${s.title}`}
                {ctx && <> · 사용 형태 <span className="jp">{ctx}</span></>}</span>;
            })}
            {word.tags.map((t) => <span key={t.id} className="text-xs rounded-full bg-leaf-50 text-leaf-600 px-2 py-1">#{t.name}</span>)}
          </div>
          {word.memo && <p className="mt-3 text-sm whitespace-pre-wrap bg-paper rounded-xl p-3">{word.memo}</p>}
          <p className="text-xs text-muted mt-3">등록 {formatDate(word.created_at)} · 수정 {formatDate(word.updated_at)}</p>
        </Section>
      </div>

      <ConfirmDialog open={confirm} danger title="단어 삭제" confirmLabel="삭제" loading={deleting}
        message={<>‘<span className="jp">{word.surface}</span>’와 뜻·예문·학습 기록이 모두 삭제되며 되돌릴 수 없습니다.</>}
        onCancel={() => setConfirm(false)} onConfirm={remove} />
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <Card className="p-4"><h2 className="font-bold text-sm text-muted mb-2">{title}</h2>{children}</Card>;
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return <div><dt className="text-xs text-muted">{label}</dt><dd className="text-lg font-bold">{value}</dd></div>;
}
