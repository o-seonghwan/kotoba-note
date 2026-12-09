import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  BookPlus, CheckSquare, Filter, GraduationCap, LayoutGrid, Plus, Search, Square, Star, Table2, Tag as TagIcon, Trash2, X,
} from "lucide-react";
import { api, type WordQuery } from "../api/client";
import type { Source, Tag, WordListItem, Wordbook } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, Chip, ConfirmDialog, EmptyState, ErrorBox, IconButton, Sheet, Spinner, inputCls } from "../components/ui";
import { Furigana, JlptBadge, SpeakButton, StatusBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { hasKanji } from "../lib/kana";
import { POS_LABEL, SORT_OPTIONS, SOURCE_KIND_LABEL, formatDate } from "../lib/labels";

interface Filters {
  jlpt: string[]; pos: string[]; status: string[]; tag_id: number[]; source_kind: string; favorite: boolean; due: boolean;
}
const EMPTY: Filters = { jlpt: [], pos: [], status: [], tag_id: [], source_kind: "", favorite: false, due: false };
const PAGE = 40;

function loadState<T>(key: string, fallback: T): T {
  try { return { ...fallback, ...JSON.parse(sessionStorage.getItem(key) || "{}") }; } catch { return fallback; }
}

export default function WordsPage() {
  const { settings, updateSettings, options, toast } = useApp();
  const nav = useNavigate();
  const [q, setQ] = useState(() => sessionStorage.getItem("words.q") || "");
  const [searchIn, setSearchIn] = useState("all");
  const [debouncedQ, setDebouncedQ] = useState(q);
  const [filters, setFilters] = useState<Filters>(() => loadState("words.filters", EMPTY));
  const [sort, setSort] = useState(() => sessionStorage.getItem("words.sort") || "recent");
  const [items, setItems] = useState<WordListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filterOpen, setFilterOpen] = useState(false);
  const [tags, setTags] = useState<Tag[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [wordbooks, setWordbooks] = useState<Wordbook[]>([]);
  // 다중 선택
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [bulkSheet, setBulkSheet] = useState<null | "tags" | "wordbook">(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const view = settings.word_view;

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQ(q), 250);
    sessionStorage.setItem("words.q", q);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => { sessionStorage.setItem("words.filters", JSON.stringify(filters)); }, [filters]);
  useEffect(() => { sessionStorage.setItem("words.sort", sort); }, [sort]);

  const query: WordQuery = useMemo(() => ({
    q: debouncedQ || undefined, search_in: searchIn, jlpt: filters.jlpt, pos: filters.pos, status: filters.status,
    tag_id: filters.tag_id, source_kind: filters.source_kind || undefined, favorite: filters.favorite || undefined,
    due: filters.due || undefined, sort,
  }), [debouncedQ, searchIn, filters, sort]);

  const load = useCallback(async (p: number) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listWords({ ...query, page: p, page_size: PAGE });
      setItems((prev) => (p === 1 ? res.items : [...prev, ...res.items]));
      setTotal(res.total);
      setPage(p);
    } catch (e) {
      setError(e instanceof Error ? e.message : "단어를 불러오지 못했습니다.");
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => { load(1); }, [load]);
  const refreshMeta = useCallback(() => {
    api.tags().then(setTags).catch(() => undefined);
    api.sources().then(setSources).catch(() => undefined);
    api.wordbooks().then(setWordbooks).catch(() => undefined);
  }, []);
  useEffect(refreshMeta, [refreshMeta]);

  const activeCount = filters.jlpt.length + filters.pos.length + filters.status.length + filters.tag_id.length
    + (filters.source_kind ? 1 : 0) + (filters.favorite ? 1 : 0) + (filters.due ? 1 : 0);

  const toggle = <K extends "jlpt" | "pos" | "status" | "tag_id">(key: K, v: Filters[K][number]) =>
    setFilters((f) => {
      const arr = f[key] as (string | number)[];
      return { ...f, [key]: arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v] };
    });

  const toggleFavorite = async (w: WordListItem) => {
    try {
      await api.updateWord(w.id, { favorite: !w.favorite });
      setItems((list) => list.map((x) => (x.id === w.id ? { ...x, favorite: !w.favorite } : x)));
    } catch (e) {
      toast(e instanceof Error ? e.message : "저장하지 못했습니다.", "error");
    }
  };

  const toggleSelect = (id: number) => setSelected((s) => {
    const n = new Set(s);
    if (n.has(id)) n.delete(id); else n.add(id);
    return n;
  });

  const selectAll = async () => {
    if (selected.size === total && total > 0) { setSelected(new Set()); return; }
    try {
      setSelected(new Set(await api.listWordIds(query)));
    } catch (e) {
      toast(e instanceof Error ? e.message : "전체 선택에 실패했습니다.", "error");
    }
  };

  const runBulk = async (action: string, extra: { tags?: string[]; wordbook_id?: number } = {}, done?: string) => {
    setBusy(true);
    try {
      const r = await api.bulk({ word_ids: [...selected], action, ...extra });
      toast(done ?? `${r.affected}개 단어에 적용했습니다.`);
      if (action === "delete") setSelected(new Set());
      setBulkSheet(null);
      setConfirmDelete(false);
      await load(1);
      refreshMeta();
    } catch (e) {
      toast(e instanceof Error ? e.message : "작업에 실패했습니다.", "error");
    } finally {
      setBusy(false);
    }
  };

  const exitSelect = () => { setSelecting(false); setSelected(new Set()); };

  return (
    <div>
      <TopBar
        title={selecting ? `${selected.size}개 선택` : "내 단어장"}
        actions={selecting ? (
          <Button variant="ghost" className="h-9 px-3" onClick={exitSelect}>완료</Button>
        ) : (
          <>
            <IconButton label={view === "card" ? "표 보기로 전환" : "카드 보기로 전환"}
              onClick={() => updateSettings({ word_view: view === "card" ? "table" : "card" })}>
              {view === "card" ? <Table2 className="size-5" /> : <LayoutGrid className="size-5" />}
            </IconButton>
            <IconButton label="여러 단어 선택" onClick={() => setSelecting(true)}><CheckSquare className="size-5" /></IconButton>
            <IconButton label="단어 직접 추가" onClick={() => nav("/words/new")}><Plus className="size-5" /></IconButton>
          </>
        )}
      />

      <div className="px-4 pt-3 space-y-2 sticky top-14 z-20 bg-paper pb-2">
        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search className="size-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="일본어·히라가나·뜻 검색" aria-label="단어 검색"
              className={`${inputCls} pl-9 pr-9`} lang="ja" />
            {q && <button aria-label="검색어 지우기" onClick={() => setQ("")} className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-muted"><X className="size-4" /></button>}
          </div>
          <button onClick={() => setFilterOpen(true)} aria-label="필터와 정렬"
            className={`relative h-11 px-3 rounded-xl border flex items-center gap-1 text-sm ${activeCount ? "border-leaf-500 text-leaf-600 bg-leaf-50" : "border-line bg-card"}`}>
            <Filter className="size-4" />필터
            {activeCount > 0 && <span className="ml-0.5 rounded-full bg-leaf-500 text-white dark:text-paper text-[11px] px-1.5">{activeCount}</span>}
          </button>
        </div>
        <div className="flex gap-1.5 overflow-x-auto no-scrollbar -mx-1 px-1">
          {[["all", "전체"], ["japanese", "일본어"], ["reading", "히라가나"], ["meaning", "한국어 뜻"], ["lemma", "기본형"]].map(([v, l]) => (
            <Chip key={v} active={searchIn === v} onClick={() => setSearchIn(v)}>{l}</Chip>
          ))}
        </div>
        <div className="flex items-center justify-between text-xs text-muted">
          <span>{total.toLocaleString()}개 단어</span>
          <select aria-label="정렬" value={sort} onChange={(e) => setSort(e.target.value)} className="bg-transparent text-ink text-sm py-1">
            {SORT_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        {selecting && (
          <button onClick={selectAll} className="text-sm text-leaf-600 font-medium">
            {selected.size === total && total > 0 ? "전체 선택 해제" : `검색 결과 전체 선택 (${total})`}
          </button>
        )}
      </div>

      {error && <ErrorBox message={error} onRetry={() => load(1)} />}

      {!error && !loading && items.length === 0 && (
        activeCount || debouncedQ ? (
          <EmptyState icon={<Search className="size-6" />} title="조건에 맞는 단어가 없습니다" description="검색어나 필터를 바꿔 보세요."
            action={<Button variant="secondary" onClick={() => { setFilters(EMPTY); setQ(""); }}>필터 초기화</Button>} />
        ) : (
          <EmptyState icon={<BookPlus className="size-6" />} title="아직 저장한 단어가 없습니다"
            description="단어를 직접 추가해 나만의 단어장을 시작해 보세요."
            action={<Button onClick={() => nav("/words/new")}><Plus className="size-4" />단어 추가</Button>} />
        )
      )}

      <div className="px-4 pb-4">
        {view === "card" ? (
          <ul className="space-y-2">
            {items.map((w) => (
              <li key={w.id}>
                <Card className={`p-3.5 flex gap-3 ${selected.has(w.id) ? "border-leaf-500 bg-leaf-50" : ""}`}>
                  {selecting && (
                    <button aria-label={`${w.surface} 선택`} onClick={() => toggleSelect(w.id)} className="text-leaf-600 self-center">
                      {selected.has(w.id) ? <CheckSquare className="size-5" /> : <Square className="size-5 text-muted" />}
                    </button>
                  )}
                  <Link to={selecting ? "#" : `/words/${w.id}`} onClick={(e) => { if (selecting) { e.preventDefault(); toggleSelect(w.id); } }}
                    className="flex-1 min-w-0">
                    <div className="flex items-baseline gap-2 flex-wrap">
                      <Furigana text={w.surface} reading={w.hiragana} className="text-2xl font-medium leading-relaxed" />
                      {w.hiragana && hasKanji(w.surface) && <span className="jp text-sm text-muted">{w.hiragana}</span>}
                    </div>
                    <p className="text-[15px] mt-0.5 line-clamp-2">{w.meanings.length ? w.meanings.join(", ") : <span className="text-muted">뜻 미입력</span>}</p>
                    <div className="flex flex-wrap items-center gap-1.5 mt-2">
                      <StatusBadge status={w.status} />
                      <JlptBadge level={w.jlpt_level} />
                      {w.pos && <span className="text-xs text-muted">{POS_LABEL[w.pos] ?? w.pos}</span>}
                      {w.tags.slice(0, 3).map((t) => <span key={t.id} className="text-xs text-leaf-600">#{t.name}</span>)}
                    </div>
                  </Link>
                  {!selecting && (
                    <div className="flex flex-col items-center -mr-1">
                      <SpeakButton text={w.lemma || w.surface} />
                      <button aria-label={w.favorite ? "즐겨찾기 해제" : "즐겨찾기"} onClick={() => toggleFavorite(w)} className="size-10 inline-flex items-center justify-center">
                        <Star className={`size-[18px] ${w.favorite ? "fill-sun text-sun" : "text-muted"}`} />
                      </button>
                    </div>
                  )}
                </Card>
              </li>
            ))}
          </ul>
        ) : items.length > 0 && (
          <Card className="overflow-x-auto">
            <table className="w-full text-sm min-w-[560px]">
              <thead className="text-xs text-muted text-left">
                <tr className="border-b border-line">
                  {selecting && <th className="w-8" />}
                  <th className="p-2.5">단어</th><th className="p-2.5">읽기</th><th className="p-2.5">뜻</th>
                  <th className="p-2.5">상태</th><th className="p-2.5">정답률</th><th className="p-2.5">다음 복습</th>
                </tr>
              </thead>
              <tbody>
                {items.map((w) => (
                  <tr key={w.id} onClick={() => (selecting ? toggleSelect(w.id) : nav(`/words/${w.id}`))}
                    className={`border-b border-line/60 last:border-0 cursor-pointer hover:bg-leaf-50 ${selected.has(w.id) ? "bg-leaf-50" : ""}`}>
                    {selecting && <td className="pl-2.5">{selected.has(w.id) ? <CheckSquare className="size-4 text-leaf-600" /> : <Square className="size-4 text-muted" />}</td>}
                    <td className="p-2.5 jp text-base whitespace-nowrap">{w.favorite && <Star className="inline size-3 fill-sun text-sun mr-1" />}{w.surface}</td>
                    <td className="p-2.5 jp text-muted whitespace-nowrap">{w.hiragana ?? "-"}</td>
                    <td className="p-2.5 max-w-[160px] truncate">{w.meanings.join(", ") || "-"}</td>
                    <td className="p-2.5 whitespace-nowrap"><StatusBadge status={w.status} /></td>
                    <td className="p-2.5">{w.accuracy == null ? "-" : `${Math.round(w.accuracy * 100)}%`}</td>
                    <td className="p-2.5 whitespace-nowrap">{formatDate(w.next_review)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        )}
        {loading && <Spinner />}
        {!loading && items.length < total && (
          <Button variant="secondary" className="w-full mt-3" onClick={() => load(page + 1)}>더 보기 ({items.length}/{total})</Button>
        )}
      </div>

      {/* 선택 작업 바 */}
      {selecting && selected.size > 0 && (
        <div className="fixed bottom-[calc(64px+env(safe-area-inset-bottom))] left-1/2 -translate-x-1/2 w-full max-w-[480px] z-40 px-3 pb-2">
          <div className="grid grid-cols-5 gap-1 bg-card border border-line rounded-2xl shadow-lg p-1.5">
            <BulkBtn icon={<GraduationCap className="size-5 text-leaf-600" />} label="학습"
              onClick={() => nav("/study", { state: { preset: { scope: { word_ids: [...selected], mode: "all", limit: Math.min(selected.size, 200) }, label: "선택한 단어" } } })} />
            <BulkBtn icon={<TagIcon className="size-5" />} label="태그" onClick={() => setBulkSheet("tags")} />
            <BulkBtn icon={<Star className="size-5" />} label="즐겨찾기" onClick={() => runBulk("set_favorite", {}, "즐겨찾기에 추가했습니다.")} />
            <BulkBtn icon={<BookPlus className="size-5" />} label="단어장" onClick={() => setBulkSheet("wordbook")} />
            <BulkBtn icon={<Trash2 className="size-5 text-berry" />} label="삭제" onClick={() => setConfirmDelete(true)} />
          </div>
        </div>
      )}

      <FilterSheet open={filterOpen} onClose={() => setFilterOpen(false)} filters={filters} setFilters={setFilters} toggle={toggle}
        tags={tags} sources={sources} posOptions={options?.pos ?? []} total={total} />

      <BulkTagSheet open={bulkSheet === "tags"} onClose={() => setBulkSheet(null)} tags={tags} busy={busy}
        onApply={(names, remove) => runBulk(remove ? "remove_tags" : "add_tags", { tags: names })} />

      <Sheet open={bulkSheet === "wordbook"} onClose={() => setBulkSheet(null)} title="단어장에 추가">
        {wordbooks.filter((b) => b.kind === "custom").length === 0 ? (
          <p className="text-sm text-muted py-4">단어장이 없습니다. 설정 → 단어장 관리에서 먼저 만들어 주세요.</p>
        ) : (
          <ul className="space-y-2">
            {wordbooks.filter((b) => b.kind === "custom").map((b) => (
              <li key={b.id}>
                <button disabled={busy} onClick={() => runBulk("add_to_wordbook", { wordbook_id: b.id }, `'${b.name}'에 추가했습니다.`)}
                  className="w-full text-left p-3 rounded-xl border border-line hover:bg-leaf-50 flex justify-between">
                  <span>{b.name}</span><span className="text-sm text-muted">{b.word_count}개</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Sheet>

      <ConfirmDialog open={confirmDelete} danger title={`${selected.size}개 단어 삭제`} confirmLabel="삭제" loading={busy}
        message="선택한 단어와 뜻·예문·학습 기록이 모두 삭제되며 되돌릴 수 없습니다. 계속할까요?"
        onCancel={() => setConfirmDelete(false)} onConfirm={() => runBulk("delete", {}, "삭제했습니다.")} />
    </div>
  );
}

function BulkBtn({ icon, label, onClick }: { icon: React.ReactNode; label: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex flex-col items-center gap-0.5 py-1.5 rounded-xl hover:bg-leaf-50 text-xs">
      {icon}{label}
    </button>
  );
}

function FilterSheet({ open, onClose, filters, setFilters, toggle, tags, sources, posOptions, total }: {
  open: boolean; onClose: () => void; filters: Filters; setFilters: (f: Filters) => void;
  toggle: <K extends "jlpt" | "pos" | "status" | "tag_id">(key: K, v: Filters[K][number]) => void;
  tags: Tag[]; sources: Source[]; posOptions: { value: string; label: string }[]; total: number;
}) {
  const { options } = useApp();
  const kinds = [...new Set(sources.map((s) => s.kind))];
  return (
    <Sheet open={open} onClose={onClose} title="필터"
      footer={<>
        <Button variant="secondary" className="flex-1" onClick={() => setFilters(EMPTY)}>초기화</Button>
        <Button className="flex-1" onClick={onClose}>{total}개 보기</Button>
      </>}>
      <div className="space-y-5">
        <Group title="빠른 필터">
          <Chip active={filters.favorite} onClick={() => setFilters({ ...filters, favorite: !filters.favorite })}>★ 즐겨찾기</Chip>
          <Chip active={filters.due} onClick={() => setFilters({ ...filters, due: !filters.due })}>복습 예정</Chip>
        </Group>
        <Group title="JLPT (추정)">
          {["N5", "N4", "N3", "N2", "N1"].map((l) => <Chip key={l} active={filters.jlpt.includes(l)} onClick={() => toggle("jlpt", l)}>{l}</Chip>)}
          <Chip active={filters.jlpt.includes("none")} onClick={() => toggle("jlpt", "none")}>미지정</Chip>
        </Group>
        <Group title="학습 상태">
          {(options?.statuses ?? []).map((s) => <Chip key={s.value} active={filters.status.includes(s.value)} onClick={() => toggle("status", s.value)}>{s.label}</Chip>)}
        </Group>
        <Group title="품사">
          {posOptions.map((p) => <Chip key={p.value} active={filters.pos.includes(p.value)} onClick={() => toggle("pos", p.value)}>{p.label}</Chip>)}
        </Group>
        {kinds.length > 0 && (
          <Group title="출처">
            {kinds.map((k) => (
              <Chip key={k} active={filters.source_kind === k} onClick={() => setFilters({ ...filters, source_kind: filters.source_kind === k ? "" : k })}>
                {SOURCE_KIND_LABEL[k] ?? k}
              </Chip>
            ))}
          </Group>
        )}
        {tags.length > 0 && (
          <Group title="태그">
            {tags.map((t) => <Chip key={t.id} active={filters.tag_id.includes(t.id)} onClick={() => toggle("tag_id", t.id)}>#{t.name}</Chip>)}
          </Group>
        )}
      </div>
    </Sheet>
  );
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="text-sm font-medium mb-2">{title}</h3>
      <div className="flex flex-wrap gap-1.5">{children}</div>
    </section>
  );
}

function BulkTagSheet({ open, onClose, tags, onApply, busy }: {
  open: boolean; onClose: () => void; tags: Tag[]; busy: boolean; onApply: (names: string[], remove: boolean) => void;
}) {
  const [input, setInput] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  useEffect(() => { if (open) { setInput(""); setPicked([]); } }, [open]);
  const names = [...new Set([...picked, ...input.split(/[,\s]+/).map((s) => s.trim()).filter(Boolean)])];
  return (
    <Sheet open={open} onClose={onClose} title="태그 변경"
      footer={<>
        <Button variant="secondary" className="flex-1" disabled={!names.length} loading={busy} onClick={() => onApply(names, true)}>태그 빼기</Button>
        <Button className="flex-1" disabled={!names.length} loading={busy} onClick={() => onApply(names, false)}>태그 붙이기</Button>
      </>}>
      <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="새 태그 (쉼표로 구분)" className={inputCls} aria-label="새 태그" />
      {tags.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mt-3">
          {tags.map((t) => (
            <Chip key={t.id} active={picked.includes(t.name)}
              onClick={() => setPicked((p) => (p.includes(t.name) ? p.filter((x) => x !== t.name) : [...p, t.name]))}>#{t.name}</Chip>
          ))}
        </div>
      )}
    </Sheet>
  );
}
