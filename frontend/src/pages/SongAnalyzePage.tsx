import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Bar, BarChart, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertCircle, CheckSquare, ClipboardPaste, FileText, ImageIcon, ShieldCheck, Sparkles, Square, Wand2 } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { AnalyzeOptions, LyricsAnalysis, LyricsItem, SongDetail, SongStatus } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Artwork, ImportanceStars, SONG_STATUS_LABEL, SONG_STATUS_ORDER, SongStatusBadge } from "../components/song-bits";
import { Button, Card, Chip, ErrorBox, Spinner, inputCls } from "../components/ui";
import { Furigana, JlptBadge, OriginBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { ACCEPTED_TYPES, renderEdited } from "../lib/image";
import { POS_LABEL } from "../lib/labels";

type Tab = "paste" | "txt" | "image";
type Row = LyricsItem & { selected: boolean; meaningText: string };
type Filter = "all" | SongStatus;

const MAX_CHARS = 20000;

export default function SongAnalyzePage() {
  const { id } = useParams();
  const songId = Number(id);
  const nav = useNavigate();
  const { aiEnabled, settings, updateSettings, toast } = useApp();
  const [song, setSong] = useState<SongDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("paste");
  const [text, setText] = useState("");
  const [source, setSource] = useState<Tab>("paste");
  const [reading, setReading] = useState(false);
  const [opts, setOpts] = useState<AnalyzeOptions>({
    include_particles: false, include_auxiliaries: false, include_interjections: false, include_proper_nouns: true, use_ai: false,
  });
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<LyricsAnalysis | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [saving, setSaving] = useState(false);
  const txtInput = useRef<HTMLInputElement>(null);
  const imgInput = useRef<HTMLInputElement>(null);
  const resultRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.getSong(songId).then(setSong).catch((e) => setLoadError(e instanceof ApiError ? e.message : "노래를 불러오지 못했습니다."));
  }, [songId]);

  const noticeOk = settings.ai_notice_acknowledged;

  const onTxt = async (f: File | undefined) => {
    if (!f) return;
    setReading(true);
    try {
      const r = await api.lyricsFromTxt(f);
      setText(r.text);
      setSource("txt");
      toast(`가사 ${r.lines}줄을 불러왔습니다. 내용을 확인해 주세요.`, "info");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "파일을 읽지 못했습니다.", "error");
    } finally {
      setReading(false);
      if (txtInput.current) txtInput.current.value = "";
    }
  };

  const onImage = async (f: File | undefined) => {
    if (!f) return;
    if (!ACCEPTED_TYPES.includes(f.type)) { toast("JPG, PNG, WEBP 이미지만 올릴 수 있습니다.", "error"); return; }
    setReading(true);
    try {
      const blob = await renderEdited(f, 0, null);
      const r = await api.lyricsFromImage(blob, f.name);
      setText(r.text);
      setSource("image");
      toast("이미지에서 가사를 읽었습니다. 잘못 읽은 글자가 없는지 확인해 주세요.", "info");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "이미지를 읽지 못했습니다.", "error");
    } finally {
      setReading(false);
      if (imgInput.current) imgInput.current.value = "";
    }
  };

  const analyze = async () => {
    setAnalyzing(true);
    setError(null);
    try {
      const r = await api.analyzeLyrics(songId, text, { ...opts, use_ai: opts.use_ai && !!aiEnabled && noticeOk });
      setResult(r);
      setRows(r.items.map((it) => ({ ...it, selected: true, meaningText: it.meanings.map((m) => m.meaning).join(", ") })));
      setFilter("all");
      setTimeout(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "가사를 분석하지 못했습니다.");
    } finally {
      setAnalyzing(false);
    }
  };

  const visible = useMemo(() => rows.filter((r) => filter === "all" || r.status === filter), [rows, filter]);
  const selectedCount = rows.filter((r) => r.selected).length;
  const allVisibleSelected = visible.length > 0 && visible.every((r) => r.selected);
  const patchRow = (key: string, p: Partial<Row>) => setRows((list) => list.map((r) => (r.key === key ? { ...r, ...p } : r)));
  const toggleVisible = () => {
    const keys = new Set(visible.map((r) => r.key));
    setRows((list) => list.map((r) => (keys.has(r.key) ? { ...r, selected: !allVisibleSelected } : r)));
  };

  const save = async () => {
    if (!result) return;
    setSaving(true);
    try {
      const items = rows.map((r) => {
        const aiMeanings = r.meanings.map((m) => m.meaning).join(", ");
        const edited = r.meaningText.trim() !== aiMeanings;
        const meanings = edited
          ? r.meaningText.split(/[,，、]/).map((m) => m.trim()).filter(Boolean).map((m) => ({ meaning: m, origin: "user" as const }))
          : r.meanings;
        const { selected, meaningText: _m, order: _o, context: _c, status: _s, existing_surface: _e, existing_meanings: _em, wrong_count: _w, ...rest } = r;
        return { ...rest, meanings, action: (!selected ? "skip" : r.word_id ? "link" : "new") as "new" | "link" | "skip" };
      });
      const res = await api.saveSongWords(songId, items,
        { total_tokens: result.stats.total_tokens, unique_words: result.stats.unique_words }, source);
      const s = res.summary;
      const msg = `새 단어 ${s.created ?? 0}개 저장, 기존 단어 ${s.linked ?? 0}개 연결` + (s.error ? `, 실패 ${s.error}개` : "");
      toast(msg, s.error ? "error" : "success");
      nav(`/songs/${songId}`, { replace: true });
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "저장하지 못했습니다.", "error");
    } finally {
      setSaving(false);
    }
  };

  if (loadError) return <div><TopBar title="가사 분석" back /><div className="p-4"><ErrorBox message={loadError} /></div></div>;
  if (!song) return <div><TopBar title="가사 분석" back /><Spinner /></div>;

  const toggle = (k: keyof AnalyzeOptions, label: string, disabled = false, hint?: string) => (
    <label className={`flex items-center justify-between gap-3 py-2 ${disabled ? "opacity-50" : ""}`}>
      <span className="text-sm">{label}{hint && <span className="block text-xs text-muted">{hint}</span>}</span>
      <input type="checkbox" className="size-5 accent-leaf-500" checked={opts[k]} disabled={disabled}
        onChange={(e) => setOpts((o) => ({ ...o, [k]: e.target.checked }))} />
    </label>
  );

  return (
    <div className="pb-24">
      <TopBar title="가사 분석" back={`/songs/${songId}`} />
      <div className="p-4 space-y-4">
        <div className="flex items-center gap-3">
          <Artwork url={song.artwork_url} />
          <div className="min-w-0">
            <p className="font-bold truncate jp" lang="ja">{song.title}</p>
            <p className="text-sm text-muted truncate jp" lang="ja">{song.artist}</p>
          </div>
        </div>

        <Card className="p-3 text-sm bg-leaf-50/60">
          <p className="font-medium flex items-center gap-1.5"><ShieldCheck className="size-4 text-leaf-600" />가사 사용 안내</p>
          <ul className="text-muted mt-1 leading-relaxed list-disc pl-4 space-y-0.5">
            <li>가사는 직접 가지고 있는 것(붙여넣기·TXT·사진)만 사용합니다. 이 앱은 가사를 검색·생성하지 않습니다.</li>
            <li>가사 원문은 저장하지 않습니다. 추출한 단어·등장 횟수·노래 정보만 저장합니다.</li>
            <li>AI 뜻 보완이나 사진 읽기를 쓰면 가사 줄 또는 사진이 Google Gemini API로 전송됩니다.</li>
          </ul>
          {!noticeOk && aiEnabled && (
            <Button className="mt-3 w-full h-10" onClick={() => updateSettings({ ai_notice_acknowledged: true })}>AI 전송 안내를 확인했습니다</Button>
          )}
        </Card>

        <section aria-label="가사 입력">
          <div className="flex gap-2 overflow-x-auto no-scrollbar" role="tablist">
            <Chip active={tab === "paste"} onClick={() => setTab("paste")}><ClipboardPaste className="size-4 inline mr-1" />붙여넣기</Chip>
            <Chip active={tab === "txt"} onClick={() => setTab("txt")}><FileText className="size-4 inline mr-1" />TXT 파일</Chip>
            <Chip active={tab === "image"} onClick={() => setTab("image")}><ImageIcon className="size-4 inline mr-1" />가사 사진</Chip>
          </div>
          <div className="mt-3">
            {tab === "txt" && (
              <div className="mb-3">
                <input ref={txtInput} type="file" accept=".txt,text/plain" className="hidden" onChange={(e) => onTxt(e.target.files?.[0])} />
                <Button variant="secondary" className="w-full" loading={reading} onClick={() => txtInput.current?.click()}>
                  <FileText className="size-4" />TXT 파일 선택 (UTF-8 · Shift_JIS)
                </Button>
              </div>
            )}
            {tab === "image" && (
              <div className="mb-3">
                {aiEnabled === false ? (
                  <p className="text-sm text-muted flex gap-1.5"><AlertCircle className="size-4 shrink-0 mt-0.5" />AI 기능이 꺼져 있어 사진에서 가사를 읽을 수 없습니다. 붙여넣기나 TXT 파일을 이용해 주세요.</p>
                ) : !noticeOk ? (
                  <p className="text-sm text-muted">위의 AI 전송 안내를 먼저 확인해 주세요.</p>
                ) : (
                  <>
                    <input ref={imgInput} type="file" accept={ACCEPTED_TYPES.join(",")} className="hidden" onChange={(e) => onImage(e.target.files?.[0])} />
                    <Button variant="secondary" className="w-full" loading={reading} onClick={() => imgInput.current?.click()}>
                      <ImageIcon className="size-4" />가사 사진 선택 → AI로 글자 읽기
                    </Button>
                    <p className="text-xs text-muted mt-1">읽은 결과는 아래 칸에 들어갑니다. 분석 전에 꼭 확인·수정해 주세요. 사진과 읽은 글자는 저장하지 않습니다.</p>
                  </>
                )}
              </div>
            )}
            <textarea
              className={`${inputCls} h-48 py-2 leading-relaxed jp resize-y`} lang="ja" value={text} maxLength={MAX_CHARS}
              onChange={(e) => { setText(e.target.value); if (tab === "paste") setSource("paste"); }}
              placeholder={"가지고 있는 가사를 붙여 넣으세요.\n例) 夜空に輝く星を見上げた"} aria-label="가사"
            />
            <p className="text-xs text-muted text-right">{text.length.toLocaleString()} / {MAX_CHARS.toLocaleString()}자</p>
          </div>
        </section>

        <Card className="px-3 py-1 divide-y divide-line">
          {toggle("include_particles", "조사 포함 (は・が・を…)")}
          {toggle("include_auxiliaries", "조동사 포함 (た・ない・たい…)")}
          {toggle("include_interjections", "감탄사 포함 (ああ・ねえ…)")}
          {toggle("include_proper_nouns", "고유명사 포함 (지명·인명)")}
          {toggle("use_ai", "AI로 뜻·문맥 의미 보완", !aiEnabled || !noticeOk,
            !aiEnabled ? "AI 기능이 꺼져 있습니다 (형태소 분석만 사용)" : !noticeOk ? "AI 전송 안내 확인 후 사용할 수 있습니다" : "단어가 나온 가사 줄이 Gemini로 전송됩니다")}
        </Card>

        {error && <ErrorBox message={error} />}
        <Button className="w-full" loading={analyzing} disabled={!text.trim() || reading} onClick={analyze}>
          <Wand2 className="size-4" />{analyzing ? "분석 중…" : "가사 분석하기"}
        </Button>
        <p className="text-xs text-muted -mt-2 text-center">분석만으로는 단어장에 저장되지 않습니다.</p>

        {result && (
          <div ref={resultRef} className="space-y-4 scroll-mt-16">
            {result.ai.error && (
              <p className="text-sm text-sun flex gap-1.5"><AlertCircle className="size-4 shrink-0 mt-0.5" />{result.ai.error}</p>
            )}
            {result.ai.used && (
              <p className="text-xs text-muted flex items-center gap-1"><Sparkles className="size-3.5 text-sky" />
                뜻·문맥 의미·JLPT는 AI가 보완했습니다{result.ai.cached ? " (저장된 결과 재사용)" : ""}. 확인 후 저장하세요.
                {result.ai.truncated && " 단어가 많아 앞 400개만 보완했습니다."}
              </p>
            )}
            <StatsView analysis={result} />

            <section aria-label="단어 목록">
              <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1">
                <Chip active={filter === "all"} onClick={() => setFilter("all")}>전체 {rows.length}</Chip>
                {SONG_STATUS_ORDER.map((s) => (
                  <Chip key={s} active={filter === s} onClick={() => setFilter(s)}>{SONG_STATUS_LABEL[s]} {result.stats.by_status[s]}</Chip>
                ))}
              </div>
              <div className="flex items-center justify-between mt-2 mb-1">
                <button type="button" onClick={toggleVisible} className="flex items-center gap-1.5 text-sm font-medium py-1">
                  {allVisibleSelected ? <CheckSquare className="size-4 text-leaf-600" /> : <Square className="size-4" />}
                  {allVisibleSelected ? "보이는 항목 선택 해제" : "보이는 항목 모두 선택"}
                </button>
                <span className="text-xs text-muted">선택 {selectedCount}개</span>
              </div>
              {visible.length === 0 ? (
                <p className="text-sm text-muted py-6 text-center">이 상태의 단어가 없습니다.</p>
              ) : (
                <ul className="space-y-2">
                  {visible.map((r) => <LyricsRow key={r.key} row={r} onChange={(p) => patchRow(r.key, p)} />)}
                </ul>
              )}
            </section>
          </div>
        )}
      </div>

      {result && (
        <div className="fixed bottom-16 left-1/2 -translate-x-1/2 w-full max-w-[480px] px-4 pb-2 z-20">
          <Button className="w-full shadow-lg" loading={saving} disabled={selectedCount === 0} onClick={save}>
            선택한 {selectedCount}개 저장 (새 단어 추가 · 기존 단어 연결)
          </Button>
        </div>
      )}
    </div>
  );
}

function LyricsRow({ row: r, onChange }: { row: Row; onChange: (p: Partial<Row>) => void }) {
  const showMeaningInput = !r.word_id;
  return (
    <li>
      <Card className={`p-3 ${r.selected ? "" : "opacity-60"}`}>
        <div className="flex items-start gap-2">
          <input type="checkbox" className="size-5 mt-1 accent-leaf-500 shrink-0" checked={r.selected}
            onChange={(e) => onChange({ selected: e.target.checked })} aria-label={`${r.lemma} 선택`} />
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <Furigana text={r.lemma} reading={r.hiragana} className="text-xl font-bold" />
              <SongStatusBadge status={r.status} />
            </div>
            <div className="flex items-center gap-2 flex-wrap text-xs text-muted mt-1">
              <span>{POS_LABEL[r.pos] ?? r.pos}</span>
              <span>{r.occurrences}회</span>
              <ImportanceStars value={r.importance} />
              <JlptBadge level={r.jlpt_level} />
            </div>
            {r.surface_forms.some((f) => f !== r.lemma) && (
              <p className="text-xs mt-1">사용 형태: <span className="jp" lang="ja">{r.surface_forms.join(" · ")}</span></p>
            )}
            {r.word_id ? (
              <p className="text-sm mt-1">{r.existing_meanings.join(", ") || <span className="text-muted">등록된 뜻 없음</span>}
                <span className="text-xs text-muted ml-1">(단어장에 있음 · 연결만 합니다)</span></p>
            ) : null}
            {showMeaningInput && (
              <div className="mt-2">
                <div className="flex items-center gap-1 mb-0.5">
                  <span className="text-xs text-muted">뜻 (쉼표로 구분)</span>
                  {r.meanings.length > 0 && r.meaningText === r.meanings.map((m) => m.meaning).join(", ") && <OriginBadge origin="ai" />}
                </div>
                <input className={`${inputCls} h-9 text-sm`} value={r.meaningText} placeholder="뜻 없이 저장해도 됩니다"
                  onChange={(e) => onChange({ meaningText: e.target.value })} aria-label={`${r.lemma} 뜻`} maxLength={300} />
              </div>
            )}
            {r.context_meaning && (
              <p className="text-xs mt-1.5 flex items-start gap-1"><Sparkles className="size-3 text-sky mt-0.5 shrink-0" aria-hidden />
                <span>이 노래에서: {r.context_meaning}</span></p>
            )}
            {r.context && <p className="text-xs text-muted mt-1 truncate jp" lang="ja" title={r.context}>「{r.context}」</p>}
          </div>
        </div>
      </Card>
    </li>
  );
}

const JLPT_KEYS = ["N5", "N4", "N3", "N2", "N1", "unknown"] as const;

function StatsView({ analysis }: { analysis: LyricsAnalysis }) {
  const st = analysis.stats;
  const tiles = [
    { label: "전체 등장", value: st.total_tokens.toLocaleString() },
    { label: "고유 단어", value: st.unique_words.toLocaleString() },
    { label: "새 단어", value: st.new.toLocaleString() },
    { label: "등록률", value: `${Math.round(st.registration_rate * 100)}%` },
    { label: "암기율", value: `${Math.round(st.mastery_rate * 100)}%` },
    { label: "이미 암기", value: st.mastered.toLocaleString() },
  ];
  const jlptData = JLPT_KEYS.map((k) => ({ key: k === "unknown" ? "미상" : k, count: st.jlpt_distribution[k] }));
  const hasJlpt = JLPT_KEYS.some((k) => k !== "unknown" && st.jlpt_distribution[k] > 0);
  return (
    <section aria-label="분석 통계" className="space-y-3">
      <div className="grid grid-cols-3 gap-2">
        {tiles.map((t) => (
          <Card key={t.label} className="p-2.5 text-center">
            <p className="text-xl font-bold tabular-nums">{t.value}</p>
            <p className="text-xs text-muted">{t.label}</p>
          </Card>
        ))}
      </div>

      {st.top_words.length > 0 && (
        <Card className="p-3">
          <p className="text-sm font-bold mb-2">자주 나온 단어</p>
          <ol className="flex flex-wrap gap-1.5">
            {st.top_words.map((w) => (
              <li key={w.lemma} className="inline-flex items-center gap-1 rounded-full bg-leaf-50 px-2.5 h-7 text-sm">
                <span className="jp" lang="ja">{w.lemma}</span><span className="text-xs text-muted tabular-nums">×{w.occurrences}</span>
              </li>
            ))}
          </ol>
        </Card>
      )}

      <Card className="p-3">
        <p className="text-sm font-bold">JLPT 수준 분포 <span className="text-xs font-normal text-muted">(추정 · 공식 분류 아님)</span></p>
        {hasJlpt ? (
          <>
            <div className="h-40 mt-2" role="img" aria-label={`JLPT 추정 분포: ${jlptData.map((d) => `${d.key} ${d.count}개`).join(", ")}`}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={jlptData} margin={{ top: 18, right: 4, bottom: 0, left: 4 }}>
                  <XAxis dataKey="key" tickLine={false} axisLine={{ stroke: "var(--color-line)" }} tick={{ fill: "var(--color-muted)", fontSize: 12 }} />
                  <YAxis hide allowDecimals={false} />
                  <Tooltip cursor={{ fill: "var(--color-leaf-50)" }} formatter={(v) => [`${v}개`, "단어 수"]}
                    contentStyle={{ background: "var(--color-card)", border: "1px solid var(--color-line)", borderRadius: 12, fontSize: 12, color: "var(--color-ink)" }} />
                  <Bar dataKey="count" fill="var(--color-leaf-500)" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false}>
                    <LabelList dataKey="count" position="top" style={{ fill: "var(--color-ink)", fontSize: 11 }} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <table className="sr-only">
              <caption>JLPT 추정 분포</caption>
              <tbody>{jlptData.map((d) => <tr key={d.key}><th>{d.key}</th><td>{d.count}</td></tr>)}</tbody>
            </table>
          </>
        ) : (
          <p className="text-sm text-muted mt-1">JLPT 추정치가 없습니다. 단어장에 수준이 입력된 단어나 AI 보완을 사용하면 표시됩니다. (임의로 수치를 만들지 않습니다)</p>
        )}
      </Card>
    </section>
  );
}
