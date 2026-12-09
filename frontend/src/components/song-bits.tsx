import { BookOpen, CheckCircle2, Circle, Music, RotateCcw, Sparkle, Star } from "lucide-react";
import type { SongStatus } from "../api/types";

export const SONG_STATUS_LABEL: Record<SongStatus, string> = {
  new: "새 단어", registered: "등록·미학습", learning: "학습 중", review_needed: "복습 필요", mastered: "암기 완료",
};
export const SONG_STATUS_ORDER: SongStatus[] = ["new", "registered", "learning", "review_needed", "mastered"];

const STYLE: Record<SongStatus, { cls: string; Icon: typeof Circle }> = {
  new: { cls: "bg-sky/15 text-sky", Icon: Sparkle },
  registered: { cls: "bg-line/60 text-muted", Icon: Circle },
  learning: { cls: "bg-sun/15 text-sun", Icon: BookOpen },
  review_needed: { cls: "bg-berry/15 text-berry", Icon: RotateCcw },
  mastered: { cls: "bg-leaf-100 text-leaf-700", Icon: CheckCircle2 },
};

/** 단어장 비교 상태 — 색상 + 아이콘 + 텍스트 */
export function SongStatusBadge({ status }: { status: SongStatus }) {
  const { cls, Icon } = STYLE[status];
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 h-6 text-xs font-medium whitespace-nowrap ${cls}`}>
      <Icon className="size-3.5" aria-hidden />{SONG_STATUS_LABEL[status]}
    </span>
  );
}

/** 규칙 기반 중요도(이 노래 안 등장 횟수·품사) 1~3 */
export function ImportanceStars({ value }: { value: number }) {
  return (
    <span className="inline-flex items-center" title={`중요도 ${value}/3 — 이 노래 안 등장 횟수와 품사로 계산`} aria-label={`중요도 ${value}/3`}>
      {[1, 2, 3].map((i) => <Star key={i} className={`size-3 ${i <= value ? "fill-sun text-sun" : "text-line"}`} aria-hidden />)}
    </span>
  );
}

export function Artwork({ url, size = 56 }: { url: string | null; size?: number }) {
  return url ? (
    <img src={url} alt="" width={size} height={size} loading="lazy" referrerPolicy="no-referrer"
      className="rounded-lg object-cover bg-line shrink-0" style={{ width: size, height: size }} />
  ) : (
    <div className="rounded-lg bg-leaf-50 text-leaf-600 flex items-center justify-center shrink-0" style={{ width: size, height: size }}>
      <Music className="size-5" aria-hidden />
    </div>
  );
}

export function ProgressBar({ value, label }: { value: number; label: string }) {
  const pct = Math.round(value * 100);
  return (
    <div className="h-1.5 rounded-full bg-line/70 overflow-hidden" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <div className="h-full bg-leaf-500 rounded-full" style={{ width: `${pct}%` }} />
    </div>
  );
}
