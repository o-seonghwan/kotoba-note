import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AlertTriangle, Plus, Trash2 } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { DuplicateMatch, Origin, Example, Relation, WordDetail, WordInput, Wordbook } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, ErrorBox, Field, IconButton, Sheet, Spinner, inputCls } from "../components/ui";
import { OriginBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { POS_LABEL, RELATION_LABEL } from "../lib/labels";

interface FormState {
  surface: string; lemma: string; kanji: string; hiragana: string; katakana: string; pos: string; jlpt_level: string;
  verb_group: string; adjective_type: string; memo: string; favorite: boolean; extra_readings: string;
  meanings: { meaning: string; note: string; origin: Origin }[];
  examples: Omit<Example, "id">[]; relations: Omit<Relation, "id" | "target_word_id">[]; tags: string; wordbook_ids: number[];
}

const blank: FormState = {
  surface: "", lemma: "", kanji: "", hiragana: "", katakana: "", pos: "", jlpt_level: "", verb_group: "", adjective_type: "",
  memo: "", favorite: false, extra_readings: "", meanings: [{ meaning: "", note: "", origin: "user" }], examples: [], relations: [], tags: "", wordbook_ids: [],
};

function fromDetail(w: WordDetail): FormState {
  return {
    surface: w.surface, lemma: w.lemma === w.surface ? "" : w.lemma, kanji: w.kanji ?? "", hiragana: w.hiragana ?? "",
    katakana: w.katakana ?? "", pos: w.pos, jlpt_level: w.jlpt_level ?? "", verb_group: w.verb_group ?? "",
    adjective_type: w.adjective_type ?? "", memo: w.memo ?? "", favorite: w.favorite,
    extra_readings: w.readings.slice(1).join(", "),
    meanings: w.meaning_details.length ? w.meaning_details.map((m) => ({ meaning: m.meaning, note: m.note ?? "", origin: m.origin })) : blank.meanings,
    examples: w.examples.map(({ sentence, translation, kind, origin }) => ({ sentence, translation, kind, origin })),
    relations: w.relations.map(({ relation_type, target_text, note, origin }) => ({ relation_type, target_text, note, origin })),
    tags: w.tags.map((t) => t.name).join(", "), wordbook_ids: w.wordbook_ids,
  };
}

const n = (s: string) => (s.trim() ? s.trim() : null);

function toInput(f: FormState): WordInput {
  return {
    surface: f.surface.trim(), lemma: n(f.lemma), kanji: n(f.kanji), hiragana: n(f.hiragana), katakana: n(f.katakana),
    pos: n(f.pos), jlpt_level: n(f.jlpt_level), verb_group: n(f.verb_group), adjective_type: n(f.adjective_type),
    memo: n(f.memo), favorite: f.favorite,
    meanings: f.meanings.filter((m) => m.meaning.trim()).map((m) => ({ meaning: m.meaning.trim(), note: n(m.note), origin: m.origin })),
    extra_readings: f.extra_readings.split(/[,、\s]+/).map((s) => s.trim()).filter(Boolean),
    examples: f.examples.filter((e) => e.sentence.trim()),
    relations: f.relations.filter((r) => r.target_text.trim()),
    tags: f.tags.split(/[,，]+/).map((s) => s.trim()).filter(Boolean),
    wordbook_ids: f.wordbook_ids,
  };
}

const DUP_TYPE: Record<string, string> = {
  same_word: "같은 단어", kana_variant: "가나 표기 차이", same_form_diff_pos: "품사가 다름", diff_reading: "읽기가 다름", homophone: "동음이의어",
};

export default function WordFormPage() {
  const { id } = useParams();
  const editing = !!id;
  const nav = useNavigate();
  const { toast, options } = useApp();
  const [form, setForm] = useState<FormState>(blank);
  const [original, setOriginal] = useState<WordDetail | null>(null);
  const [loading, setLoading] = useState(editing);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wordbooks, setWordbooks] = useState<Wordbook[]>([]);
  const [dups, setDups] = useState<DuplicateMatch[] | null>(null);
  const [overwrite, setOverwrite] = useState(false);

  useEffect(() => {
    api.wordbooks().then((b) => setWordbooks(b.filter((x) => x.kind === "custom"))).catch(() => undefined);
    if (!editing) return;
    api.getWord(Number(id))
      .then((w) => { setOriginal(w); setForm(fromDetail(w)); })
      .catch((e) => setLoadError(e.message))
      .finally(() => setLoading(false));
  }, [id, editing]);

  const set = <K extends keyof FormState>(k: K, v: FormState[K]) => setForm((f) => ({ ...f, [k]: v }));

  const save = async (forceSeparate = false) => {
    setError(null);
    if (!form.surface.trim()) { setError("일본어 표기를 입력해 주세요."); return; }
    setSaving(true);
    try {
      if (editing) {
        const { wordbook_ids: _ignored, ...body } = toInput(form);
        void _ignored;
        await api.updateWord(Number(id), body);
        toast("수정 내용을 저장했습니다.");
        nav(`/words/${id}`, { replace: true });
      } else {
        const w = await api.createWord({ ...toInput(form), force_separate: forceSeparate });
        toast("단어를 저장했습니다.");
        nav(`/words/${w.id}`, { replace: true });
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setDups((e.data as { matches: DuplicateMatch[] }).matches);
      } else {
        setError(e instanceof Error ? e.message : "저장하지 못했습니다.");
      }
    } finally {
      setSaving(false);
    }
  };

  const resolve = async (action: "keep_existing" | "add_meaning" | "update_existing" | "add_source" | "save_separate" | "skip", target?: DuplicateMatch) => {
    if (action === "skip") { setDups(null); toast("저장하지 않았습니다.", "info"); nav(-1); return; }
    if (action === "save_separate") { setDups(null); await save(true); return; }
    if (!target) return;
    setSaving(true);
    try {
      const r = await api.mergeWord(target.word_id, action, toInput(form), overwrite);
      const msg = action === "keep_existing" ? "기존 단어를 그대로 유지했습니다."
        : action === "add_source" ? "기존 단어에 출처를 연결했습니다."
        : action === "add_meaning" ? `기존 단어에 뜻 ${r.added_meanings}개를 추가했습니다.`
        : `기존 단어 정보를 업데이트했습니다.${r.skipped_user_fields.length ? ` (직접 수정한 ${r.skipped_user_fields.length}개 항목은 유지)` : ""}`;
      toast(msg);
      setDups(null);
      nav(`/words/${target.word_id}`, { replace: true });
    } catch (e) {
      toast(e instanceof Error ? e.message : "처리하지 못했습니다.", "error");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <><TopBar title="단어 수정" back /><Spinner /></>;
  if (loadError) return <><TopBar title="단어 수정" back /><ErrorBox message={loadError} /></>;

  const isVerb = form.pos === "verb";
  const isAdj = form.pos === "i_adj" || form.pos === "na_adj";
  const origins = original?.field_origins ?? {};

  return (
    <div>
      <TopBar title={editing ? "단어 수정" : "단어 직접 추가"} back
        actions={<Button className="h-9 px-4 mr-1" onClick={() => save()} loading={saving}>저장</Button>} />
      <form className="p-4 space-y-4" onSubmit={(e) => { e.preventDefault(); save(); }}>
        {error && <div role="alert" className="text-sm text-berry bg-berry/10 rounded-xl p-3">{error}</div>}
        {editing && original && original.user_edited.length > 0 && (
          <p className="text-xs text-muted">직접 수정한 항목은 이후 AI 보완 시 동의 없이 덮어쓰지 않습니다.</p>
        )}

        <Card className="p-4 space-y-3">
          <h2 className="font-bold">기본 정보</h2>
          <Field label="일본어 표기" required hint="예: 食べる, コーヒー, ずっと">
            <input lang="ja" className={`${inputCls} jp text-lg`} value={form.surface} onChange={(e) => set("surface", e.target.value)} autoFocus={!editing} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="히라가나 읽기"><Labeled origin={origins.hiragana}><input lang="ja" className={`${inputCls} jp`} value={form.hiragana} onChange={(e) => set("hiragana", e.target.value)} placeholder="たべる" /></Labeled></Field>
            <Field label="사전 기본형" hint="비우면 표기와 같음"><input lang="ja" className={`${inputCls} jp`} value={form.lemma} onChange={(e) => set("lemma", e.target.value)} /></Field>
          </div>
          <div>
            <span className="text-sm font-medium">한국어 뜻</span>
            <div className="space-y-2 mt-1">
              {form.meanings.map((m, i) => (
                <div key={i} className="flex gap-2 items-center">
                  <input className={inputCls} value={m.meaning} placeholder={`뜻 ${i + 1}`} aria-label={`뜻 ${i + 1}`}
                    onChange={(e) => set("meanings", form.meanings.map((x, j) => (j === i ? { ...x, meaning: e.target.value, origin: "user" } : x)))} />
                  <OriginBadge origin={m.origin} />
                  {form.meanings.length > 1 && (
                    <IconButton type="button" label="뜻 삭제" onClick={() => set("meanings", form.meanings.filter((_, j) => j !== i))}><Trash2 className="size-4" /></IconButton>
                  )}
                </div>
              ))}
              <button type="button" className="text-sm text-leaf-600 font-medium inline-flex items-center gap-1"
                onClick={() => set("meanings", [...form.meanings, { meaning: "", note: "", origin: "user" }])}><Plus className="size-4" />뜻 추가</button>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="품사">
              <select className={inputCls} value={form.pos} onChange={(e) => set("pos", e.target.value)}>
                <option value="">미분류</option>
                {(options?.pos ?? Object.entries(POS_LABEL).filter(([k]) => k).map(([value, label]) => ({ value, label }))).map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
              </select>
            </Field>
            <Field label="JLPT 수준 (추정)">
              <select className={inputCls} value={form.jlpt_level} onChange={(e) => set("jlpt_level", e.target.value)}>
                <option value="">모름</option>
                {["N5", "N4", "N3", "N2", "N1"].map((l) => <option key={l}>{l}</option>)}
              </select>
            </Field>
          </div>
          {isVerb && (
            <Field label="동사 그룹">
              <select className={inputCls} value={form.verb_group} onChange={(e) => set("verb_group", e.target.value)}>
                <option value="">모름</option><option value="godan">1그룹 (5단 동사)</option><option value="ichidan">2그룹 (1단 동사)</option><option value="irregular">3그룹 (する·来る)</option>
              </select>
            </Field>
          )}
          {isAdj && (
            <Field label="형용사 종류">
              <select className={inputCls} value={form.adjective_type} onChange={(e) => set("adjective_type", e.target.value)}>
                <option value="">모름</option><option value="i">い형용사</option><option value="na">な형용사</option>
              </select>
            </Field>
          )}
        </Card>

        <details className="group" open={editing}>
          <summary className="cursor-pointer text-sm font-medium text-leaf-600 py-1">선택 정보 (한자·가타카나·예문·유의어·태그·메모)</summary>
          <div className="space-y-4 mt-3">
            <Card className="p-4 space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <Field label="한자 표기"><input lang="ja" className={`${inputCls} jp`} value={form.kanji} onChange={(e) => set("kanji", e.target.value)} /></Field>
                <Field label="가타카나"><input lang="ja" className={`${inputCls} jp`} value={form.katakana} onChange={(e) => set("katakana", e.target.value)} /></Field>
              </div>
              <Field label="다른 읽기" hint="쉼표로 구분 (예: こんにち)"><input lang="ja" className={`${inputCls} jp`} value={form.extra_readings} onChange={(e) => set("extra_readings", e.target.value)} /></Field>
            </Card>

            <Card className="p-4 space-y-3">
              <h3 className="font-bold text-sm">예문</h3>
              {form.examples.map((ex, i) => (
                <div key={i} className="space-y-1.5 border-b border-line pb-3 last:border-0">
                  <div className="flex items-center gap-2">
                    <input lang="ja" className={`${inputCls} jp`} value={ex.sentence} placeholder="日本語の例文" aria-label={`예문 ${i + 1}`}
                      onChange={(e) => set("examples", form.examples.map((x, j) => (j === i ? { ...x, sentence: e.target.value, origin: "user" } : x)))} />
                    <IconButton type="button" label="예문 삭제" onClick={() => set("examples", form.examples.filter((_, j) => j !== i))}><Trash2 className="size-4" /></IconButton>
                  </div>
                  <input className={inputCls} value={ex.translation ?? ""} placeholder="한국어 해석" aria-label={`예문 ${i + 1} 해석`}
                    onChange={(e) => set("examples", form.examples.map((x, j) => (j === i ? { ...x, translation: e.target.value } : x)))} />
                  <OriginBadge origin={ex.origin} />
                </div>
              ))}
              <button type="button" className="text-sm text-leaf-600 font-medium inline-flex items-center gap-1"
                onClick={() => set("examples", [...form.examples, { sentence: "", translation: "", kind: "basic", origin: "user" }])}><Plus className="size-4" />예문 추가</button>
            </Card>

            <Card className="p-4 space-y-3">
              <h3 className="font-bold text-sm">유의어·반의어·관련 표현</h3>
              {form.relations.map((r, i) => (
                <div key={i} className="flex gap-2 items-center">
                  <select className={`${inputCls} w-28`} value={r.relation_type} aria-label="관계 종류"
                    onChange={(e) => set("relations", form.relations.map((x, j) => (j === i ? { ...x, relation_type: e.target.value as Relation["relation_type"] } : x)))}>
                    {Object.entries(RELATION_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                  <input lang="ja" className={`${inputCls} jp`} value={r.target_text} aria-label="관련 단어"
                    onChange={(e) => set("relations", form.relations.map((x, j) => (j === i ? { ...x, target_text: e.target.value, origin: "user" } : x)))} />
                  <IconButton type="button" label="삭제" onClick={() => set("relations", form.relations.filter((_, j) => j !== i))}><Trash2 className="size-4" /></IconButton>
                </div>
              ))}
              <button type="button" className="text-sm text-leaf-600 font-medium inline-flex items-center gap-1"
                onClick={() => set("relations", [...form.relations, { relation_type: "synonym", target_text: "", note: null, origin: "user" }])}><Plus className="size-4" />추가</button>
            </Card>

            <Card className="p-4 space-y-3">
              <Field label="태그" hint="쉼표로 구분"><input className={inputCls} value={form.tags} onChange={(e) => set("tags", e.target.value)} placeholder="음식, 여행" /></Field>
              {!editing && wordbooks.length > 0 && (
                <div>
                  <span className="text-sm font-medium">단어장</span>
                  <div className="flex flex-wrap gap-1.5 mt-1">
                    {wordbooks.map((b) => (
                      <label key={b.id} className="inline-flex items-center gap-1.5 text-sm border border-line rounded-full px-3 h-9">
                        <input type="checkbox" checked={form.wordbook_ids.includes(b.id)}
                          onChange={(e) => set("wordbook_ids", e.target.checked ? [...form.wordbook_ids, b.id] : form.wordbook_ids.filter((x) => x !== b.id))} />
                        {b.name}
                      </label>
                    ))}
                  </div>
                </div>
              )}
              <Field label="개인 메모"><textarea className={`${inputCls} h-24 py-2`} value={form.memo} onChange={(e) => set("memo", e.target.value)} /></Field>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.favorite} onChange={(e) => set("favorite", e.target.checked)} />즐겨찾기</label>
            </Card>
          </div>
        </details>
        <Button type="submit" className="w-full" loading={saving}>저장</Button>
      </form>

      <Sheet open={!!dups} onClose={() => setDups(null)} title="비슷한 단어가 이미 있어요">
        <p className="text-sm text-muted mb-3">처리 방식을 골라 주세요. 아무것도 자동으로 합치지 않습니다.</p>
        <div className="space-y-3">
          {dups?.map((d) => (
            <Card key={d.word_id} className="p-3">
              <div className="flex items-start gap-2">
                <AlertTriangle className="size-4 text-sun mt-1 shrink-0" />
                <div className="flex-1">
                  <p><span className="jp text-lg">{d.surface}</span> <span className="jp text-sm text-muted">{d.hiragana}</span>
                    <span className="ml-2 text-xs rounded bg-sun/10 text-sun px-1.5 py-0.5">{DUP_TYPE[d.match_type] ?? d.match_type}</span></p>
                  <p className="text-sm">{d.meanings.join(", ") || "뜻 없음"} · {POS_LABEL[d.pos] ?? d.pos}</p>
                  <p className="text-xs text-muted mt-1">{d.reason}</p>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2 mt-3">
                <Button variant="secondary" className="h-10 text-sm" disabled={saving} onClick={() => resolve("keep_existing", d)}>기존 단어 유지</Button>
                <Button variant={d.suggested_action === "add_meaning" ? "primary" : "secondary"} className="h-10 text-sm" disabled={saving} onClick={() => resolve("add_meaning", d)}>새로운 뜻 추가</Button>
                <Button variant="secondary" className="h-10 text-sm" disabled={saving} onClick={() => resolve("update_existing", d)}>기존 정보 업데이트</Button>
                <Button variant={d.suggested_action === "add_source" ? "primary" : "secondary"} className="h-10 text-sm" disabled={saving} onClick={() => resolve("add_source", d)}>출처만 추가</Button>
              </div>
            </Card>
          ))}
          <label className="flex items-start gap-2 text-xs text-muted">
            <input type="checkbox" checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)} className="mt-0.5" />
            '기존 정보 업데이트' 시 내가 직접 수정했던 항목도 덮어쓰기 (기본: 보호)
          </label>
          <div className="grid grid-cols-2 gap-2">
            <Button variant="secondary" disabled={saving} onClick={() => resolve("save_separate")}>별도 단어로 저장</Button>
            <Button variant="ghost" disabled={saving} onClick={() => resolve("skip")}>저장 제외</Button>
          </div>
        </div>
      </Sheet>
    </div>
  );
}

function Labeled({ origin, children }: { origin?: string; children: React.ReactNode }) {
  return (
    <div className="relative">
      {children}
      {origin && origin !== "user" && <span className="absolute right-2 top-1/2 -translate-y-1/2"><OriginBadge origin={origin as Origin} /></span>}
    </div>
  );
}
