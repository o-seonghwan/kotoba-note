import { useState } from "react";
import { BookOpen, CheckCircle2, Circle, Loader2, PlayCircle, RotateCcw, Sparkles, Volume2 } from "lucide-react";
import type { Origin, Status } from "../api/types";
import { alignFurigana } from "../lib/kana";
import { ORIGIN_LABEL, STATUS_LABEL } from "../lib/labels";
import { speakJapanese } from "../lib/speech";
import { useApp } from "../lib/AppContext";

/** 한자 위에 후리가나 표시. 설정(show_furigana)으로 숨길 수 있다. */
export function Furigana({ text, reading, className = "" }: { text: string; reading?: string | null; className?: string }) {
  const segs = alignFurigana(text, reading);
  return (
    <span className={`jp ${className}`} lang="ja">
      <span className="jp-scale">
        {segs.map((s, i) => (s.ruby ? <ruby key={i}>{s.text}<rt>{s.ruby}</rt></ruby> : <span key={i}>{s.text}</span>))}
      </span>
    </span>
  );
}

export function SpeakButton({ text, size = "md" }: { text: string; size?: "sm" | "md" }) {
  const { settings, toast } = useApp();
  const [busy, setBusy] = useState(false);
  const play = async (e: React.MouseEvent) => {
    e.stopPropagation();
    e.preventDefault();
    setBusy(true);
    try {
      await speakJapanese(text, { rate: settings.tts_rate, voiceURI: settings.tts_voice || undefined });
    } catch (err) {
      toast(err instanceof Error ? err.message : "음성을 재생하지 못했습니다.", "error");
    } finally {
      setBusy(false);
    }
  };
  const cls = size === "sm" ? "size-8" : "size-10";
  return (
    <button type="button" onClick={play} aria-label={`${text} 발음 듣기`} title="발음 듣기"
      className={`${cls} shrink-0 inline-flex items-center justify-center rounded-full text-leaf-600 hover:bg-leaf-50`}>
      {busy ? <Loader2 className="size-4 animate-spin" /> : <Volume2 className="size-[18px]" />}
    </button>
  );
}

const STATUS_STYLE: Record<Status, { cls: string; Icon: typeof Circle }> = {
  unlearned: { cls: "bg-line/60 text-muted", Icon: Circle },
  started: { cls: "bg-sky/15 text-sky", Icon: PlayCircle },
  learning: { cls: "bg-sun/15 text-sun", Icon: BookOpen },
  review_needed: { cls: "bg-berry/15 text-berry", Icon: RotateCcw },
  mastered: { cls: "bg-leaf-100 text-leaf-700", Icon: CheckCircle2 },
};

/** 숙련도 상태 — 색상 + 아이콘 + 텍스트로 구분 */
export function StatusBadge({ status }: { status: Status }) {
  const { cls, Icon } = STATUS_STYLE[status] ?? STATUS_STYLE.unlearned;
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 h-6 text-xs font-medium ${cls}`}>
      <Icon className="size-3.5" aria-hidden />{STATUS_LABEL[status]}
    </span>
  );
}

export function JlptBadge({ level }: { level: string | null }) {
  if (!level) return null;
  return (
    <span className="inline-flex items-center rounded-md border border-leaf-300 text-leaf-600 px-1.5 h-5 text-[11px] font-medium" title="AI·사용자 추정 수준이며 공식 JLPT 분류가 아닙니다">
      {level}<span className="ml-0.5 text-[10px] opacity-70">추정</span>
    </span>
  );
}

export function OriginBadge({ origin }: { origin: Origin | undefined }) {
  if (!origin || origin === "user") return null;
  const ai = origin === "ai";
  return (
    <span className={`inline-flex items-center gap-0.5 rounded px-1.5 h-5 text-[11px] ${ai ? "bg-sky/10 text-sky" : "bg-sun/10 text-sun"}`}>
      {ai && <Sparkles className="size-3" aria-hidden />}{ORIGIN_LABEL[origin]}
    </span>
  );
}
