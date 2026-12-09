import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { CheckCircle2, Keyboard, Volume2 } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { Direction, StudyCard } from "../api/types";
import { TopBar } from "../components/AppShell";
import { ProgressBar } from "../components/song-bits";
import { Button, Card, EmptyState } from "../components/ui";
import { Furigana, JlptBadge, SpeakButton } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { POS_LABEL } from "../lib/labels";
import { speakJapanese } from "../lib/speech";
import { DIRECTION_LABEL, RATINGS, formatInterval, loadFlash, saveFlash, type FlashSession } from "../lib/study";

const MAX_REQUEUE = 2; // '다시'를 누른 카드는 이번 학습 끝에 최대 2번 더 나온다

export default function FlashcardPage() {
  const nav = useNavigate();
  const { settings, toast } = useApp();
  const [session, setSession] = useState<FlashSession | null>(() => loadFlash());
  const [flipped, setFlipped] = useState(false);
  const [sending, setSending] = useState(false);
  const [done, setDone] = useState<FlashSession | null>(null);
  const shownAt = useRef(Date.now());
  const touchX = useRef<number | null>(null);

  const card: StudyCard | undefined = session?.cards[session.index];
  const dir: Direction = session?.dirs[session.index] ?? "jp_ko";

  const speak = useCallback((text: string) => {
    speakJapanese(text, { rate: settings.tts_rate, voiceURI: settings.tts_voice || undefined })
      .catch((e) => toast(e instanceof Error ? e.message : "음성을 재생하지 못했습니다.", "error"));
  }, [settings.tts_rate, settings.tts_voice, toast]);

  useEffect(() => {
    shownAt.current = Date.now();
    setFlipped(false);
    if (card && dir === "audio_meaning") speak(card.hiragana || card.surface);
  }, [session?.index, card?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const rate = useCallback(async (rating: number) => {
    if (!session || !card || sending) return;
    setSending(true);
    try {
      const res = await api.studyReview({ word_id: card.id, rating, direction: dir, elapsed_ms: Date.now() - shownAt.current });
      const next: FlashSession = { ...session, counts: { ...session.counts, [rating]: session.counts[String(rating) as "1"] + 1 }, index: session.index + 1 };
      if (rating === 1 && (session.requeued[card.id] ?? 0) < MAX_REQUEUE) {
        next.cards = [...session.cards, { ...card, is_new: false, intervals: res.intervals }];
        next.dirs = [...session.dirs, dir];
        next.requeued = { ...session.requeued, [card.id]: (session.requeued[card.id] ?? 0) + 1 };
      }
      if (next.index >= next.cards.length) {
        saveFlash(null);
        setDone(next);
        setSession(null);
      } else {
        saveFlash(next);
        setSession(next);
      }
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "평가를 저장하지 못했습니다. 다시 눌러 주세요.", "error");
    } finally {
      setSending(false);
    }
  }, [session, card, dir, sending, toast]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!card || e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        if (!flipped) setFlipped(true);
      } else if (flipped && ["1", "2", "3", "4"].includes(e.key)) {
        rate(Number(e.key));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [card, flipped, rate]);

  if (done) {
    const total = Object.values(done.counts).reduce((a, b) => a + b, 0);
    return (
      <div>
        <TopBar title="플래시카드" back="/study" />
        <div className="p-4 space-y-4">
          <Card className="p-5 text-center">
            <CheckCircle2 className="size-10 text-leaf-500 mx-auto" aria-hidden />
            <p className="text-lg font-bold mt-2">학습을 마쳤어요</p>
            <p className="text-sm text-muted">{done.label} · 평가 {total}번</p>
            <dl className="grid grid-cols-4 gap-2 mt-4">
              {RATINGS.map((r) => (
                <div key={r.value} className={`rounded-xl border p-2 ${r.cls}`}>
                  <dt className="text-xs">{r.label}</dt><dd className="text-xl font-bold tabular-nums">{done.counts[String(r.value) as "1"]}</dd>
                </div>
              ))}
            </dl>
            <p className="text-xs text-muted mt-3">평가에 따라 각 단어의 다음 복습일이 정해졌습니다(FSRS).</p>
          </Card>
          <div className="grid grid-cols-2 gap-2">
            <Button variant="secondary" onClick={() => nav("/review")}>복습 일정 보기</Button>
            <Button onClick={() => nav("/study")}>학습 센터로</Button>
          </div>
        </div>
      </div>
    );
  }

  if (!session || !card) {
    return (
      <div>
        <TopBar title="플래시카드" back="/study" />
        <EmptyState icon={<Keyboard className="size-6" />} title="진행 중인 플래시카드가 없습니다"
          description="학습 센터에서 범위와 방향을 골라 시작하세요." action={<Link to="/study" className="text-leaf-600 underline">학습 센터로</Link>} />
      </div>
    );
  }

  const progress = session.index / session.cards.length;

  return (
    <div className="flex flex-col min-h-[calc(100dvh-72px)]">
      <TopBar title={session.label} back="/study"
        actions={<span className="text-sm text-muted tabular-nums pr-2">{session.index + 1}/{session.cards.length}</span>} />
      <div className="px-4 pt-3"><ProgressBar value={progress} label="학습 진행률" /></div>

      <div className="flex-1 p-4 flex flex-col">
        <p className="text-xs text-muted mb-2 flex items-center gap-2">
          <span>{DIRECTION_LABEL[dir]}</span>
          {card.is_new ? <span className="rounded bg-sky/10 text-sky px-1.5">새 단어</span> : <span className="rounded bg-leaf-50 text-leaf-600 px-1.5">복습</span>}
        </p>
        <div role="button" tabIndex={0} aria-label={flipped ? "카드 뒷면" : "카드를 눌러 정답 확인"}
          onClick={() => !flipped && setFlipped(true)}
          onTouchStart={(e) => { touchX.current = e.touches[0].clientX; }}
          onTouchEnd={(e) => {
            if (!flipped || touchX.current === null) return;
            const dx = e.changedTouches[0].clientX - touchX.current;
            touchX.current = null;
            if (dx < -80) rate(1);
            else if (dx > 80) rate(3);
          }}
          className="flex-1 min-h-[300px] rounded-3xl border border-line bg-card shadow-sm p-6 flex flex-col items-center justify-center text-center select-none cursor-pointer focus-visible:outline-2 focus-visible:outline-leaf-500">
          <Front card={card} dir={dir} onSpeak={speak} />
          {flipped ? (
            <div className="mt-6 pt-6 border-t border-line w-full space-y-2">
              <Back card={card} dir={dir} />
            </div>
          ) : (
            <p className="text-xs text-muted mt-8">눌러서 정답 확인 · 스페이스바</p>
          )}
        </div>
      </div>

      <div className="sticky bottom-16 bg-paper/95 backdrop-blur px-4 pt-2 pb-3 border-t border-line/60">
        {flipped ? (
          <>
            <div className="grid grid-cols-4 gap-2">
              {RATINGS.map((r) => (
                <button key={r.value} type="button" disabled={sending} onClick={() => rate(r.value)}
                  className={`h-16 rounded-xl border bg-card flex flex-col items-center justify-center disabled:opacity-50 ${r.cls}`}>
                  <span className="font-bold text-[15px]">{r.label}</span>
                  <span className="text-[11px] opacity-80">{formatInterval(card.intervals[String(r.value) as "1"])}</span>
                </button>
              ))}
            </div>
            <p className="text-[11px] text-muted text-center mt-1.5">키보드 1~4 · 모바일은 왼쪽으로 밀면 ‘다시’, 오른쪽으로 밀면 ‘보통’</p>
          </>
        ) : (
          <Button className="w-full h-14" onClick={() => setFlipped(true)}>정답 보기</Button>
        )}
      </div>
    </div>
  );
}

function Front({ card, dir, onSpeak }: { card: StudyCard; dir: Direction; onSpeak: (t: string) => void }) {
  switch (dir) {
    case "ko_jp":
      return <p className="text-2xl font-bold leading-snug">{card.meanings.join(", ")}</p>;
    case "kana_kanji":
      return (
        <div>
          <p className="jp text-4xl font-bold" lang="ja">{card.hiragana}</p>
          {card.meanings.length > 0 && <p className="text-sm text-muted mt-2">{card.meanings.join(", ")}</p>}
        </div>
      );
    case "audio_meaning":
      return (
        <button type="button" onClick={(e) => { e.stopPropagation(); onSpeak(card.hiragana || card.surface); }}
          className="size-24 rounded-full bg-leaf-50 text-leaf-600 flex items-center justify-center" aria-label="음성 다시 듣기">
          <Volume2 className="size-10" aria-hidden />
        </button>
      );
    case "example_word":
      return (
        <div>
          <p className="jp text-xl leading-relaxed" lang="ja">{card.example?.blank}</p>
          {card.example?.translation && <p className="text-sm text-muted mt-2">{card.example.translation}</p>}
        </div>
      );
    default: // jp_ko, kanji_kana — 앞면에는 읽기를 보여 주지 않는다
      return <p className="jp text-5xl font-bold" lang="ja">{card.surface}</p>;
  }
}

function Back({ card, dir }: { card: StudyCard; dir: Direction }) {
  return (
    <>
      <div className="flex items-center justify-center gap-1">
        <Furigana text={card.surface} reading={card.hiragana} className="text-3xl font-bold" />
        <SpeakButton text={card.hiragana || card.surface} />
      </div>
      {dir !== "kanji_kana" || card.meanings.length ? (
        <p className="text-lg">{card.meanings.join(", ") || <span className="text-muted text-sm">뜻 미입력</span>}</p>
      ) : null}
      {dir === "kanji_kana" && <p className="jp text-2xl text-leaf-600" lang="ja">{card.hiragana}</p>}
      <div className="flex items-center justify-center gap-2 text-xs text-muted">
        <span>{POS_LABEL[card.pos] ?? card.pos}</span><JlptBadge level={card.jlpt_level} />
      </div>
      {card.example && (
        <div className="text-sm text-left bg-paper rounded-xl p-3 mt-2">
          <p className="jp" lang="ja">{card.example.sentence}</p>
          {card.example.translation && <p className="text-muted mt-0.5">{card.example.translation}</p>}
        </div>
      )}
    </>
  );
}
