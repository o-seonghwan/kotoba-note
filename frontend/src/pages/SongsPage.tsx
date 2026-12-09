import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChevronRight, ExternalLink, Music, PenLine, Search } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { Song, SongSearchResult } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Artwork, ProgressBar } from "../components/song-bits";
import { Button, Card, EmptyState, ErrorBox, Field, Sheet, Spinner, inputCls } from "../components/ui";
import { useApp } from "../lib/AppContext";

/** 노래 검색·선택, 직접 입력, 내 노래 목록 */
export default function SongsPage() {
  const nav = useNavigate();
  const { toast } = useApp();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<SongSearchResult[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [mine, setMine] = useState<Song[] | null>(null);
  const [mineError, setMineError] = useState<string | null>(null);
  const [manual, setManual] = useState(false);
  const [mTitle, setMTitle] = useState("");
  const [mArtist, setMArtist] = useState("");
  const [choosing, setChoosing] = useState<string | null>(null);

  const loadMine = () => {
    setMineError(null);
    api.songs().then(setMine).catch((e) => setMineError(e instanceof ApiError ? e.message : "노래 목록을 불러오지 못했습니다."));
  };
  useEffect(loadMine, []);

  const search = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!q.trim()) return;
    setSearching(true);
    setSearchError(null);
    try {
      setResults(await api.songSearch(q.trim()));
    } catch (err) {
      setSearchError(err instanceof ApiError ? err.message : "검색하지 못했습니다.");
      setResults(null);
    } finally {
      setSearching(false);
    }
  };

  const choose = async (body: Partial<SongSearchResult> & { title: string; artist?: string }, key: string) => {
    setChoosing(key);
    try {
      const song = await api.createSong(body);
      if (song.already_exists) toast("이미 등록된 노래입니다. 가사를 다시 분석할 수 있어요.", "info");
      nav(`/songs/${song.id}/analyze`);
    } catch (err) {
      toast(err instanceof ApiError ? err.message : "노래를 등록하지 못했습니다.", "error");
    } finally {
      setChoosing(null);
    }
  };

  return (
    <div>
      <TopBar title="노래로 단어 모으기" back="/collect" />
      <div className="p-4 space-y-4">
        <form onSubmit={search} className="flex gap-2">
          <input className={inputCls} value={q} onChange={(e) => setQ(e.target.value)} placeholder="노래 제목 또는 가수 (예: 夜に駆ける)"
            aria-label="노래 검색어" enterKeyHint="search" />
          <Button type="submit" loading={searching} disabled={!q.trim()} className="shrink-0" aria-label="검색"><Search className="size-4" /></Button>
        </form>
        <p className="text-xs text-muted -mt-2">노래 정보는 Apple iTunes 검색 API로 찾습니다. 가사는 제공되지 않으며, 다음 화면에서 가지고 있는 가사를 직접 넣습니다.</p>

        {searchError && <ErrorBox message={searchError} onRetry={() => search()} />}
        {searching && <Spinner label="검색 중…" />}
        {results && !searching && (
          <section aria-label="검색 결과">
            <h2 className="text-sm font-bold mb-2">검색 결과 {results.length}곡</h2>
            {results.length === 0 ? (
              <p className="text-sm text-muted">검색 결과가 없습니다. 다른 표기(일본어·영문)로 찾거나 노래 정보를 직접 입력해 주세요.</p>
            ) : (
              <ul className="space-y-2">
                {results.map((r) => (
                  <li key={r.external_id}>
                    <Card className="p-3 flex items-center gap-3">
                      <Artwork url={r.artwork_url} />
                      <div className="flex-1 min-w-0">
                        <p className="font-bold truncate jp" lang="ja">{r.title}</p>
                        <p className="text-sm text-muted truncate jp" lang="ja">{r.artist}</p>
                        <p className="text-xs text-muted truncate">
                          {[r.album, r.release_date?.slice(0, 4)].filter(Boolean).join(" · ")}
                          {r.service_url && (
                            <a href={r.service_url} target="_blank" rel="noopener noreferrer" className="ml-1 inline-flex items-center gap-0.5 text-leaf-600 underline">
                              Apple Music<ExternalLink className="size-3" aria-hidden />
                            </a>
                          )}
                        </p>
                      </div>
                      <Button variant="secondary" className="h-9 px-3 text-sm shrink-0" loading={choosing === r.external_id}
                        onClick={() => choose(r, r.external_id)}>선택</Button>
                    </Card>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        <button type="button" onClick={() => setManual(true)} className="w-full flex items-center gap-2 text-sm text-leaf-600 font-medium py-2">
          <PenLine className="size-4" />찾는 노래가 없나요? 노래 정보 직접 입력
        </button>

        <section aria-label="내 노래">
          <h2 className="text-sm font-bold mb-2">내 노래</h2>
          {mineError && <ErrorBox message={mineError} onRetry={loadMine} />}
          {!mine && !mineError && <Spinner />}
          {mine && mine.length === 0 && (
            <EmptyState icon={<Music className="size-6" />} title="아직 등록한 노래가 없어요" description="좋아하는 일본 노래를 검색해서 가사 속 단어를 모아 보세요." />
          )}
          {mine && mine.length > 0 && (
            <ul className="space-y-2">
              {mine.map((s) => (
                <li key={s.id}>
                  <Link to={`/songs/${s.id}`}>
                    <Card className="p-3 flex items-center gap-3 hover:bg-leaf-50">
                      <Artwork url={s.artwork_url} size={48} />
                      <div className="flex-1 min-w-0">
                        <p className="font-bold truncate jp" lang="ja">{s.title}</p>
                        <p className="text-xs text-muted truncate">
                          <span className="jp" lang="ja">{s.artist}</span> · 단어 {s.word_count}개 · 완성도 {Math.round(s.completion * 100)}%
                        </p>
                        <div className="mt-1.5"><ProgressBar value={s.completion} label={`${s.title} 완성도`} /></div>
                      </div>
                      <ChevronRight className="size-5 text-muted" />
                    </Card>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <Sheet open={manual} onClose={() => setManual(false)} title="노래 정보 직접 입력"
        footer={<Button className="w-full" disabled={!mTitle.trim()} loading={choosing === "manual"}
          onClick={() => choose({ title: mTitle.trim(), artist: mArtist.trim() }, "manual")}>등록하고 가사 넣기</Button>}>
        <div className="space-y-3">
          <Field label="노래 제목" required><input className={inputCls} value={mTitle} onChange={(e) => setMTitle(e.target.value)} maxLength={300} /></Field>
          <Field label="가수"><input className={inputCls} value={mArtist} onChange={(e) => setMArtist(e.target.value)} maxLength={300} /></Field>
        </div>
      </Sheet>
    </div>
  );
}
