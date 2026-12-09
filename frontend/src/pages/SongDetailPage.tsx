import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ExternalLink, FileText, Layers, ListChecks, Music, Trash2 } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { SongDetail } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Artwork, ImportanceStars, ProgressBar } from "../components/song-bits";
import { Button, Card, Chip, ConfirmDialog, EmptyState, ErrorBox, IconButton, Spinner } from "../components/ui";
import { Furigana, JlptBadge, SpeakButton, StatusBadge } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { POS_LABEL, formatDate } from "../lib/labels";

type Filter = "all" | "unknown" | "frequent" | "wrong";
const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "전체" }, { value: "unknown", label: "모르는 단어" },
  { value: "frequent", label: "자주 나온 단어" }, { value: "wrong", label: "틀린 단어" },
];
const SOURCE_LABEL = { paste: "붙여넣기", txt: "TXT 파일", image: "가사 사진" } as const;

export default function SongDetailPage() {
  const { id } = useParams();
  const songId = Number(id);
  const nav = useNavigate();
  const { toast } = useApp();
  const [song, setSong] = useState<SongDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const load = () => {
    setError(null);
    api.getSong(songId).then(setSong).catch((e) => setError(e instanceof ApiError ? e.message : "노래를 불러오지 못했습니다."));
  };
  useEffect(load, [songId]);

  const words = useMemo(() => {
    if (!song) return [];
    switch (filter) {
      case "unknown": return song.words.filter((w) => w.status === "unlearned" || w.status === "review_needed");
      case "frequent": return song.words.filter((w) => w.occurrences >= 2);
      case "wrong": return [...song.words.filter((w) => w.wrong_count > 0)].sort((a, b) => b.wrong_count - a.wrong_count);
      default: return song.words;
    }
  }, [song, filter]);

  // 지금 고른 필터의 단어로 학습 설정 화면을 연다
  const study = (kind: "flashcard" | "quiz") => {
    nav("/study", { state: { preset: { kind, label: `♪ ${song?.title ?? "노래"}`,
      scope: { mode: "all", song_id: songId, song_filter: filter, limit: Math.min(Math.max(words.length, 1), 200) } } } });
  };

  const remove = async () => {
    setDeleting(true);
    try {
      await api.deleteSong(songId);
      toast("노래를 삭제했습니다. 단어는 단어장에 그대로 남아 있습니다.");
      nav("/songs", { replace: true });
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "삭제하지 못했습니다.", "error");
      setDeleting(false);
    }
  };

  if (error) return <div><TopBar title="노래" back="/songs" /><div className="p-4"><ErrorBox message={error} onRetry={load} /></div></div>;
  if (!song) return <div><TopBar title="노래" back="/songs" /><Spinner /></div>;

  const counts: Record<Filter, number> = {
    all: song.words.length,
    unknown: song.words.filter((w) => w.status === "unlearned" || w.status === "review_needed").length,
    frequent: song.words.filter((w) => w.occurrences >= 2).length,
    wrong: song.wrong_count,
  };

  return (
    <div>
      <TopBar title="노래" back="/songs"
        actions={<IconButton label="노래 삭제" onClick={() => setConfirmDelete(true)}><Trash2 className="size-5" /></IconButton>} />
      <div className="p-4 space-y-4">
        <div className="flex gap-3">
          <Artwork url={song.artwork_url} size={88} />
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-bold leading-snug jp" lang="ja">{song.title}</h2>
            <p className="text-sm text-muted jp" lang="ja">{song.artist}</p>
            <p className="text-xs text-muted mt-0.5">{[song.album, song.release_date?.slice(0, 4)].filter(Boolean).join(" · ")}</p>
            {song.service_url && (
              <a href={song.service_url} target="_blank" rel="noopener noreferrer" className="text-xs text-leaf-600 underline inline-flex items-center gap-0.5 mt-1">
                Apple Music에서 듣기<ExternalLink className="size-3" aria-hidden />
              </a>
            )}
          </div>
        </div>

        <Card className="p-3">
          <div className="flex items-baseline justify-between">
            <p className="text-sm font-bold">노래 완성도</p>
            <p className="text-2xl font-bold tabular-nums">{Math.round(song.completion * 100)}%</p>
          </div>
          <div className="mt-2"><ProgressBar value={song.completion} label="노래 완성도" /></div>
          <p className="text-xs text-muted mt-2">
            단어 {song.word_count}개 중 암기 완료 {song.mastered}개 · 학습 중 {song.learning}개
            {song.analysis_summary.analyzed_at && <> · 마지막 분석 {formatDate(song.analysis_summary.analyzed_at)}</>}
            {song.lyrics_source && <> · 가사: {SOURCE_LABEL[song.lyrics_source]}</>}
          </p>
          <p className="text-xs text-muted mt-1">완성도 = 이 노래 단어 중 암기 완료 비율</p>
        </Card>

        <Button variant="secondary" className="w-full" onClick={() => nav(`/songs/${song.id}/analyze`)}>
          <FileText className="size-4" />{song.word_count ? "가사 다시 분석하기" : "가사 넣고 단어 모으기"}
        </Button>

        {song.word_count === 0 ? (
          <EmptyState icon={<Music className="size-6" />} title="아직 모은 단어가 없어요" description="가사를 넣어 분석하면 이 노래의 단어장이 만들어집니다." />
        ) : (
          <section aria-label="노래 단어">
            <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1">
              {FILTERS.map((f) => (
                <Chip key={f.value} active={filter === f.value} onClick={() => setFilter(f.value)}>{f.label} {counts[f.value]}</Chip>
              ))}
            </div>
            <div className="grid grid-cols-2 gap-2 mt-2">
              <Button disabled={!words.length} onClick={() => study("flashcard")}><Layers className="size-4" />플래시카드</Button>
              <Button variant="secondary" disabled={!words.length} onClick={() => study("quiz")}><ListChecks className="size-4" />퀴즈</Button>
            </div>
            <p className="text-xs text-muted mt-1">‘{FILTERS.find((f) => f.value === filter)?.label}’ {words.length}개로 학습합니다.</p>
            {words.length === 0 ? (
              <p className="text-sm text-muted py-6 text-center">
                {filter === "wrong" ? "아직 틀린 단어가 없습니다. 퀴즈 기록이 생기면 표시됩니다." : "해당하는 단어가 없습니다."}
              </p>
            ) : (
              <ul className="mt-2 space-y-2">
                {words.map((w) => (
                  <li key={w.id}>
                    <Link to={`/words/${w.id}`}>
                      <Card className="p-3 hover:bg-leaf-50">
                        <div className="flex items-start gap-2">
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-2 flex-wrap">
                              <Furigana text={w.surface} reading={w.hiragana} className="text-lg font-bold" />
                              <StatusBadge status={w.status} />
                            </div>
                            <p className="text-sm mt-0.5 truncate">{w.meanings.join(", ") || <span className="text-muted">뜻 미입력</span>}</p>
                            <div className="flex items-center gap-2 flex-wrap text-xs text-muted mt-1">
                              <span>{POS_LABEL[w.pos] ?? w.pos}</span>
                              <span>{w.occurrences}회 등장</span>
                              <ImportanceStars value={w.importance} />
                              <JlptBadge level={w.jlpt_level} />
                              {w.wrong_count > 0 && <span className="text-berry">오답 {w.wrong_count}</span>}
                            </div>
                            {w.surface_forms.some((f) => f !== w.surface) && (
                              <p className="text-xs mt-1">사용 형태: <span className="jp" lang="ja">{w.surface_forms.join(" · ")}</span></p>
                            )}
                            {w.context_meaning && <p className="text-xs text-muted mt-0.5">이 노래에서: {w.context_meaning}</p>}
                          </div>
                          <SpeakButton text={w.surface} size="sm" />
                        </div>
                      </Card>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </div>

      <ConfirmDialog open={confirmDelete} danger loading={deleting} title="노래를 삭제할까요?"
        message="노래 정보와 노래 단어장이 삭제됩니다. 모은 단어와 학습 기록은 단어장에 그대로 남습니다."
        confirmLabel="삭제" onConfirm={remove} onCancel={() => setConfirmDelete(false)} />
    </div>
  );
}
