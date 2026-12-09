import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, CheckSquare, Copy, Image as ImageIcon, Plus, Square, Trash2 } from "lucide-react";
import { api } from "../api/client";
import type { Origin, ScanAction, ScanItem } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, ConfirmDialog, IconButton, Sheet, inputCls } from "../components/ui";
import { OriginBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { POS_LABEL } from "../lib/labels";

export interface ReviewGroup {
  scanId: number; fileName: string; thumb: string | null; note: string | null; isVocab: boolean; items: ScanItem[];
}

interface Row extends ScanItem {
  selected: boolean;
  action: ScanAction;
  overwrite: boolean;
  resultMsg?: string;
  sessionDupOf?: string;
}

const ACTION_LABEL: Record<ScanAction, string> = {
  new: "새 단어로 저장", keep_existing: "기존 단어 유지", add_meaning: "새로운 뜻 추가", update_existing: "기존 정보 업데이트",
  add_source: "출처만 추가", save_separate: "별도 단어로 저장", skip: "저장 제외",
};
const DUP_TYPE: Record<string, string> = {
  same_word: "같은 단어", kana_variant: "가나 표기 차이", same_form_diff_pos: "품사 다름", diff_reading: "읽기 다름", homophone: "동음이의어",
};

const toRow = (it: ScanItem): Row => ({ ...it, selected: true, action: it.suggested_action, overwrite: false });

/** 여러 사진에 같은 단어가 있으면 첫 번째만 선택하고 나머지는 선택 해제 + 안내 */
function markSessionDuplicates(rows: Row[]): Row[] {
  const seen = new Map<string, string>();
  return rows.map((r) => {
    const key = `${r.lemma}|${r.hiragana ?? ""}`;
    const first = seen.get(key);
    if (!first) { seen.set(key, r.client_id); return r; }
    return { ...r, selected: false, sessionDupOf: first };
  });
}

export default function ScanReview({ groups, onBack, onFinished }: { groups: ReviewGroup[]; onBack: () => void; onFinished: () => void }) {
  const { toast, options } = useApp();
  const nav = useNavigate();
  const [rows, setRows] = useState<Row[]>(() => markSessionDuplicates(groups.flatMap((g) => g.items.map((it) => toRow({ ...it, scan_id: g.scanId })))));
  const [onlyReview, setOnlyReview] = useState(false);
  const [viewer, setViewer] = useState<ReviewGroup | null>(null);
  const [saving, setSaving] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const timers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});

  useEffect(() => {
    window.scrollTo(0, 0);
    return () => Object.values(timers.current).forEach(clearTimeout);
  }, []);

  const update = (id: string, p: Partial<Row>, recheck = false) => {
    setRows((list) => list.map((r) => (r.client_id === id ? { ...r, ...p } : r)));
    if (!recheck) return;
    clearTimeout(timers.current[id]);
    timers.current[id] = setTimeout(async () => {
      let target: Row | undefined;
      setRows((list) => { target = list.find((r) => r.client_id === id); return list; });
      if (!target || !target.surface.trim()) return;
      try {
        const [res] = await api.scanCheckDuplicates([{ client_id: id, surface: target.surface, lemma: target.lemma, hiragana: target.hiragana,
          pos: target.pos, meanings: target.meanings.map((m) => m.meaning) }]);
        setRows((list) => list.map((r) => (r.client_id === id ? {
          ...r, duplicates: res.duplicates, target_word_id: res.target_word_id,
          action: r.action === "skip" ? "skip" : res.suggested_action,
        } : r)));
      } catch { /* 재검사 실패는 저장 시 서버가 다시 막아 준다 */ }
    }, 600);
  };

  /** 저장 후 남은 항목의 중복 정보를 한 번에 다시 계산한다 (방금 저장한 단어와의 중복 포함). */
  const recheckAll = async (list: Row[]) => {
    try {
      const res = await api.scanCheckDuplicates(list.filter((r) => r.surface.trim()).map((r) => ({
        client_id: r.client_id, surface: r.surface, lemma: r.lemma, hiragana: r.hiragana, pos: r.pos,
        meanings: r.meanings.map((m) => m.meaning) })));
      const by = new Map(res.map((x) => [x.client_id, x]));
      setRows((cur) => cur.map((r) => {
        const x = by.get(r.client_id);
        return x ? { ...r, duplicates: x.duplicates, target_word_id: x.target_word_id,
          action: r.action === "skip" ? "skip" : x.suggested_action } : r;
      }));
    } catch { /* 실패해도 저장 시 서버가 중복을 다시 막는다 */ }
  };

  const editField = (r: Row, field: "surface" | "lemma" | "hiragana" | "pos" | "jlpt_level", value: string) => {
    const origins: Record<string, Origin> = { ...r.field_origins, [field]: "user" };
    update(r.client_id, { [field]: value, field_origins: origins } as Partial<Row>, field !== "jlpt_level");
  };

  const visible = onlyReview ? rows.filter((r) => r.needs_review || r.duplicates.length) : rows;
  const selected = rows.filter((r) => r.selected);
  const allSelected = rows.length > 0 && selected.length === rows.length;
  const stats = useMemo(() => ({
    review: rows.filter((r) => r.needs_review).length,
    dup: rows.filter((r) => r.duplicates.some((d) => ["same_word", "kana_variant"].includes(d.match_type))).length,
  }), [rows]);

  const addManual = (scanId: number) => {
    const blank: Row = toRow({
      client_id: crypto.randomUUID().slice(0, 12), scan_id: scanId, surface: "", lemma: "", kanji: null, hiragana: null, pos: "",
      verb_group: null, adjective_type: null, jlpt_level: null, meanings: [], example_sentence: null, example_translation: null,
      example_origin: null, translation_origin: null, conjugated_form: null, confidence: 1, needs_review: false, review_reasons: [],
      field_origins: { surface: "user" }, duplicates: [], suggested_action: "new", target_word_id: null,
    });
    setRows((l) => [...l, blank]);
  };

  const save = async (only: Row[]) => {
    const targets = only.filter((r) => r.surface.trim());
    if (!targets.length) { toast("저장할 단어를 선택해 주세요.", "info"); return; }
    if (targets.some((r) => ["keep_existing", "add_meaning", "update_existing", "add_source"].includes(r.action) && !r.target_word_id)) {
      toast("기존 단어와 합치려면 중복 후보를 선택해 주세요.", "error");
      return;
    }
    setSaving(true);
    try {
      const res = await api.scanCommit(targets.map((r) => ({
        ...r, lemma: r.lemma || r.surface, action: r.action, overwrite_user_edits: r.overwrite,
        meanings: r.meanings.filter((m) => m.meaning.trim()),
        verb_group: r.pos === "verb" ? r.verb_group : null,
        adjective_type: r.pos === "i_adj" ? "i" : r.pos === "na_adj" ? "na" : null,
      })));
      const byId = new Map(res.results.map((x) => [x.client_id, x]));
      const finishedIds = new Set(res.results.filter((x) => ["created", "merged", "skipped"].includes(x.status)).map((x) => x.client_id));
      const remaining = rows.filter((r) => !finishedIds.has(r.client_id)).map((r) => {
        const x = byId.get(r.client_id);
        return x ? { ...r, resultMsg: x.message ?? undefined } : r;
      });
      const s = res.summary;
      toast(`저장 완료: 새 단어 ${s.created ?? 0}개, 기존 단어 반영 ${s.merged ?? 0}개${s.skipped ? `, 제외 ${s.skipped}개` : ""}`);
      if ((s.duplicate ?? 0) + (s.error ?? 0) > 0) toast(`${(s.duplicate ?? 0) + (s.error ?? 0)}개는 저장하지 못했습니다. 표시된 안내를 확인해 주세요.`, "error");
      setRows(remaining);
      if (!remaining.length) { onFinished(); nav("/words"); }
      else await recheckAll(remaining);
    } catch (e) {
      toast(e instanceof Error ? e.message : "저장하지 못했습니다.", "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <TopBar title="결과 검토" back={false} actions={<Button variant="ghost" className="h-9 px-3" onClick={() => setConfirmLeave(true)}>이전</Button>} />
      <div className="px-4 pt-3 space-y-2 sticky top-14 z-20 bg-paper pb-2">
        <p className="text-xs text-muted">AI 분석 결과는 아직 저장되지 않았습니다. 확인·수정한 뒤 저장하세요.</p>
        <div className="flex items-center gap-2 text-sm">
          <button className="inline-flex items-center gap-1.5 font-medium" onClick={() => setRows((l) => l.map((r) => ({ ...r, selected: !allSelected })))}>
            {allSelected ? <CheckSquare className="size-5 text-leaf-600" /> : <Square className="size-5 text-muted" />}전체 선택
          </button>
          <span className="text-muted">({selected.length}/{rows.length})</span>
          <label className="ml-auto inline-flex items-center gap-1.5 text-xs">
            <input type="checkbox" checked={onlyReview} onChange={(e) => setOnlyReview(e.target.checked)} />확인 필요만 ({stats.review + stats.dup})
          </label>
        </div>
      </div>

      <div className="px-4 pb-40 space-y-5">
        {groups.map((g) => {
          const items = visible.filter((r) => r.scan_id === g.scanId);
          return (
            <section key={g.scanId}>
              <div className="flex items-center gap-2 mb-2">
                <button onClick={() => setViewer(g)} className="size-12 rounded-lg overflow-hidden bg-line/50 shrink-0" aria-label={`${g.fileName} 원본 보기`}>
                  {g.thumb ? <img src={g.thumb} alt="" className="size-full object-cover" /> : <ImageIcon className="size-5 m-auto" />}
                </button>
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium truncate">{g.fileName}</p>
                  <button className="text-xs text-leaf-600" onClick={() => setViewer(g)}>원본 이미지와 비교</button>
                </div>
                <Button variant="ghost" className="h-9 px-2 text-sm" onClick={() => addManual(g.scanId)}><Plus className="size-4" />누락 단어</Button>
              </div>
              {!g.isVocab && <p className="text-xs text-sun mb-2">이 이미지에서 일본어 단어를 찾지 못했습니다.</p>}
              {g.note && <p className="text-xs text-muted mb-2">AI 메모: {g.note}</p>}
              <ul className="space-y-2">
                {items.map((r) => (
                  <ReviewCard key={r.client_id} r={r} posOptions={options?.pos ?? []}
                    onToggle={() => update(r.client_id, { selected: !r.selected })}
                    onField={(f, v) => editField(r, f, v)}
                    onMeanings={(text) => update(r.client_id, {
                      meanings: text.split(/[,，、]/).map((m) => m.trim()).filter(Boolean).map((m) => ({
                        meaning: m, origin: r.meanings.find((x) => x.meaning === m)?.origin ?? "user",
                      })),
                    })}
                    onAction={(a, target) => update(r.client_id, { action: a, ...(target !== undefined ? { target_word_id: target } : {}) })}
                    onOverwrite={(v) => update(r.client_id, { overwrite: v })}
                    onRemove={() => setRows((l) => l.filter((x) => x.client_id !== r.client_id))} />
                ))}
                {items.length === 0 && <li className="text-sm text-muted text-center py-4">표시할 단어가 없습니다.</li>}
              </ul>
            </section>
          );
        })}
      </div>

      <div className="fixed bottom-[calc(64px+env(safe-area-inset-bottom))] left-1/2 -translate-x-1/2 w-full max-w-[480px] z-30 px-4 pb-3 pt-2 bg-gradient-to-t from-paper via-paper to-transparent">
        <div className="grid grid-cols-2 gap-2">
          <Button variant="secondary" loading={saving} onClick={() => save(rows)}>전체 저장 ({rows.length})</Button>
          <Button loading={saving} onClick={() => save(selected)} disabled={!selected.length}>선택 저장 ({selected.length})</Button>
        </div>
      </div>

      <Sheet open={!!viewer} onClose={() => setViewer(null)} title="원본 이미지">
        {viewer?.thumb && <img src={viewer.thumb} alt={viewer.fileName} className="w-full rounded-lg" />}
        <p className="text-xs text-muted mt-2">분석에 사용한(회전·자르기 적용) 이미지입니다. 추출 결과와 비교해 보세요.</p>
        <ul className="mt-3 text-sm space-y-1">
          {rows.filter((r) => r.scan_id === viewer?.scanId).map((r) => (
            <li key={r.client_id} className="flex gap-2"><span className="jp">{r.surface}</span><span className="text-muted">{r.meanings.map((m) => m.meaning).join(", ")}</span></li>
          ))}
        </ul>
      </Sheet>
      <ConfirmDialog open={confirmLeave} title="검토를 중단할까요?" message="이미지 목록으로 돌아갑니다. 검토 중 수정한 내용은 사라지고, 분석 결과는 다시 열 수 있습니다."
        confirmLabel="돌아가기" onCancel={() => setConfirmLeave(false)} onConfirm={() => { setConfirmLeave(false); onBack(); }} />
    </div>
  );
}

function ReviewCard({ r, posOptions, onToggle, onField, onMeanings, onAction, onOverwrite, onRemove }: {
  r: Row; posOptions: { value: string; label: string }[];
  onToggle: () => void; onField: (f: "surface" | "lemma" | "hiragana" | "pos" | "jlpt_level", v: string) => void;
  onMeanings: (text: string) => void; onAction: (a: ScanAction, target?: number | null) => void;
  onOverwrite: (v: boolean) => void; onRemove: () => void;
}) {
  const [meaningText, setMeaningText] = useState(r.meanings.map((m) => m.meaning).join(", "));
  const strongDup = r.duplicates.filter((d) => ["same_word", "kana_variant", "same_form_diff_pos", "diff_reading"].includes(d.match_type));
  const refDup = r.duplicates.filter((d) => d.match_type === "homophone");
  const fo = r.field_origins;
  const mergeAction = ["keep_existing", "add_meaning", "update_existing", "add_source"].includes(r.action);
  const flagged = r.needs_review || strongDup.length > 0;

  return (
    <li>
      <Card className={`p-3 ${!r.selected ? "opacity-60" : ""} ${r.needs_review ? "border-sun/60" : ""}`}>
        <div className="flex items-start gap-2">
          <button onClick={onToggle} aria-label={r.selected ? "선택 해제" : "선택"} className="mt-2">
            {r.selected ? <CheckSquare className="size-5 text-leaf-600" /> : <Square className="size-5 text-muted" />}
          </button>
          <div className="flex-1 min-w-0 space-y-2">
            <div className="grid grid-cols-2 gap-2">
              <LabeledInput label="일본어" origin={fo.surface} value={r.surface} jp onChange={(v) => onField("surface", v)} />
              <LabeledInput label="읽기" origin={fo.hiragana} value={r.hiragana ?? ""} jp onChange={(v) => onField("hiragana", v)} />
              <LabeledInput label="기본형" origin={fo.lemma} value={r.lemma} jp onChange={(v) => onField("lemma", v)} />
              <label className="block">
                <span className="text-[11px] text-muted flex items-center gap-1">품사 <OriginBadge origin={fo.pos} /></span>
                <select className={`${inputCls} h-10 text-sm`} value={r.pos} onChange={(e) => onField("pos", e.target.value)}>
                  <option value="">미분류</option>
                  {posOptions.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
                </select>
              </label>
            </div>
            <label className="block">
              <span className="text-[11px] text-muted flex items-center gap-1">한국어 뜻 (쉼표로 구분) {r.meanings[0] && <OriginBadge origin={r.meanings[0].origin} />}</span>
              <input className={`${inputCls} h-10 text-sm`} value={meaningText}
                onChange={(e) => { setMeaningText(e.target.value); onMeanings(e.target.value); }} />
            </label>
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
              {r.conjugated_form && <span>이미지 표기: <span className="jp text-ink">{r.conjugated_form}</span> → 기본형으로 저장</span>}
              {r.jlpt_level && <span className="inline-flex items-center gap-1">JLPT {r.jlpt_level} 추정 <OriginBadge origin="ai" /></span>}
              {r.example_sentence && <span className="w-full">예문(이미지): <span className="jp text-ink">{r.example_sentence}</span>{r.example_translation && ` — ${r.example_translation}`}</span>}
            </div>
            {r.needs_review && (
              <div className="rounded-lg bg-sun/10 text-sun text-xs p-2 flex gap-1.5">
                <AlertTriangle className="size-3.5 shrink-0 mt-0.5" />
                <div><b>확인 필요</b>{r.review_reasons.length > 0 && <ul className="list-disc list-inside">{r.review_reasons.map((x, i) => <li key={i}>{x}</li>)}</ul>}</div>
              </div>
            )}
            {!r.needs_review && r.review_reasons.length > 0 && <p className="text-xs text-muted">{r.review_reasons.join(" ")}</p>}

            {strongDup.length > 0 && (
              <div className="rounded-lg border border-line p-2 space-y-1.5">
                <p className="text-xs font-medium flex items-center gap-1"><Copy className="size-3.5" />단어장에 비슷한 단어가 있어요</p>
                {strongDup.map((d) => (
                  <label key={d.word_id} className="flex items-start gap-2 text-xs">
                    <input type="radio" name={`t-${r.client_id}`} checked={r.target_word_id === d.word_id} onChange={() => onAction(r.action === "new" ? d.suggested_action : r.action, d.word_id)} className="mt-0.5" />
                    <span><span className="jp text-sm">{d.surface}</span> {d.hiragana} · {d.meanings.join(", ") || "뜻 없음"} · {POS_LABEL[d.pos] ?? d.pos}
                      <span className="ml-1 rounded bg-sun/10 text-sun px-1">{DUP_TYPE[d.match_type]}</span></span>
                  </label>
                ))}
              </div>
            )}
            {refDup.length > 0 && <p className="text-[11px] text-muted">참고: 동음이의어 {refDup.map((d) => d.surface).join(", ")} (별도 단어)</p>}

            <div className="flex items-center gap-2">
              <select aria-label="처리 방식" value={r.action} className={`${inputCls} h-10 text-sm flex-1`}
                onChange={(e) => onAction(e.target.value as ScanAction)}>
                {(Object.keys(ACTION_LABEL) as ScanAction[])
                  .filter((a) => strongDup.length > 0 || ["new", "skip"].includes(a))
                  .map((a) => <option key={a} value={a}>{ACTION_LABEL[a]}</option>)}
              </select>
              <IconButton label="이 단어 삭제" onClick={onRemove}><Trash2 className="size-4 text-berry" /></IconButton>
            </div>
            {r.action === "update_existing" && (
              <label className="flex items-center gap-1.5 text-[11px] text-muted">
                <input type="checkbox" checked={r.overwrite} onChange={(e) => onOverwrite(e.target.checked)} />내가 직접 수정했던 항목도 덮어쓰기
              </label>
            )}
            {mergeAction && !r.target_word_id && <p className="text-xs text-berry">합칠 기존 단어를 위에서 선택해 주세요.</p>}
            {r.sessionDupOf && <p className="text-xs text-sun">다른 사진에서도 추출된 단어라 선택을 해제했습니다. 필요하면 다시 선택하세요.</p>}
            {r.resultMsg && <p className="text-xs text-berry">{r.resultMsg}</p>}
            {flagged && !r.resultMsg && r.action === "new" && strongDup.length > 0 && <p className="text-[11px] text-muted">그대로 저장하면 중복으로 막힐 수 있어요. 처리 방식을 골라 주세요.</p>}
          </div>
        </div>
      </Card>
    </li>
  );
}

function LabeledInput({ label, origin, value, onChange, jp }: { label: string; origin?: Origin; value: string; onChange: (v: string) => void; jp?: boolean }) {
  return (
    <label className="block">
      <span className="text-[11px] text-muted flex items-center gap-1">{label} <OriginBadge origin={origin} /></span>
      <input lang={jp ? "ja" : undefined} className={`${inputCls} h-10 ${jp ? "jp" : ""}`} value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}
