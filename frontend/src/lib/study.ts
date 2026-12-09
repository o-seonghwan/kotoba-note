import type { ConjForm, Direction, ErrorType, QuestionType, StudyCard, StudyMode, StudyScope } from "../api/types";

export const MODE_LABEL: Record<StudyMode, string> = {
  mixed: "복습 + 새 단어", due: "복습 예정만", new: "새 단어만", wrong: "오답 단어", favorite: "즐겨찾기", weak: "취약 단어", all: "전체",
};

export const DIRECTION_LABEL: Record<Direction, string> = {
  jp_ko: "일본어 → 뜻", ko_jp: "뜻 → 일본어", kanji_kana: "한자 → 히라가나", kana_kanji: "히라가나 → 한자",
  audio_meaning: "음성 → 뜻", example_word: "예문 → 단어",
};

export const QTYPE_GROUPS: { title: string; types: { value: QuestionType; label: string }[] }[] = [
  { title: "객관식", types: [
    { value: "mc_meaning", label: "일본어 → 뜻" }, { value: "mc_word", label: "뜻 → 일본어" },
    { value: "mc_reading", label: "한자 → 읽기" }, { value: "mc_kanji", label: "히라가나 → 한자" },
  ] },
  { title: "주관식", types: [
    { value: "in_meaning", label: "뜻 입력" }, { value: "in_word", label: "일본어 입력" },
    { value: "in_reading", label: "히라가나 입력" }, { value: "in_kanji", label: "한자 입력" },
  ] },
  { title: "듣기", types: [{ value: "mc_listen", label: "듣고 고르기" }, { value: "listen_input", label: "듣고 입력" }] },
  { title: "예문 빈칸", types: [{ value: "cloze_mc", label: "빈칸 고르기" }, { value: "cloze_input", label: "빈칸 입력" }] },
  { title: "활용 (동사·형용사만, 숙련도에는 반영 안 함)", types: [{ value: "conj_mc", label: "활용형 고르기" }, { value: "conj_input", label: "활용형 입력" }] },
];

export const VERB_FORM_LABEL: Partial<Record<ConjForm, string>> = {
  masu: "ます형", te: "て형", ta: "た형", nai: "ない형", potential: "가능형", passive: "수동형", causative: "사역형",
  volitional: "의지형", imperative: "명령형", conditional: "조건형(ば)",
};
export const ADJ_FORM_LABEL: Partial<Record<ConjForm, string>> = {
  negative: "현재 부정", past: "과거 긍정", past_negative: "과거 부정",
};

export function formatDuration(sec: number | null | undefined): string {
  if (sec == null) return "-";
  const m = Math.floor(sec / 60), s = sec % 60;
  return m ? `${m}분 ${s}초` : `${s}초`;
}

export const ERROR_TYPE_LABEL: Record<ErrorType, string> = {
  meaning: "뜻을 기억 못 함", reading: "한자 읽기 오류", kanji: "한자 표기 오류", confusion: "비슷한 단어 혼동",
  conjugation: "동사 활용 오류", listening: "듣기 오류",
};

export const RATINGS = [
  { value: 1, label: "다시", key: "1", cls: "border-berry/50 text-berry" },
  { value: 2, label: "어려움", key: "2", cls: "border-sun/50 text-sun" },
  { value: 3, label: "보통", key: "3", cls: "border-leaf-300 text-leaf-600" },
  { value: 4, label: "쉬움", key: "4", cls: "border-sky/50 text-sky" },
] as const;

export function formatInterval(days: number): string {
  if (days < 1 / 24) return `${Math.max(1, Math.round(days * 1440))}분`;
  if (days < 1) return `${Math.round(days * 24)}시간`;
  if (days < 30) return `${Math.round(days)}일`;
  if (days < 365) return `${Math.round(days / 30)}개월`;
  return `${(days / 365).toFixed(1)}년`;
}

export const DEFAULT_SCOPE: StudyScope = { mode: "mixed", limit: 20, shuffle: true, jlpt: [], pos: [], song_filter: "all" };

// ───────── 플래시카드 진행 상태 (이 브라우저에 저장 → 화면을 떠났다가 이어서 학습) ─────────
export interface FlashSession {
  cards: StudyCard[];
  dirs: Direction[];           // 각 카드에 쓸 방향(이어하기 때 바뀌지 않도록 미리 정함)
  index: number;
  directions: Direction[];     // 사용자가 고른 방향
  counts: Record<"1" | "2" | "3" | "4", number>;
  requeued: Record<number, number>;
  label: string;
  startedAt: string;
}

const KEY = "kotoba.flashSession";

export function pickDirection(card: StudyCard, chosen: Direction[], canSpeak: boolean): Direction {
  const ok = chosen.filter((d) => card.directions.includes(d) && (d !== "audio_meaning" || canSpeak));
  if (ok.length) return ok[Math.floor(Math.random() * ok.length)];
  return card.directions.find((d) => d !== "audio_meaning" || canSpeak) ?? "jp_ko";
}

export function saveFlash(s: FlashSession | null) {
  try {
    if (s) localStorage.setItem(KEY, JSON.stringify(s));
    else localStorage.removeItem(KEY);
  } catch { /* 저장 공간이 없으면 이어하기만 안 될 뿐 학습은 계속된다 */ }
}

export function loadFlash(): FlashSession | null {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) || "null") as FlashSession | null;
    return s && Array.isArray(s.cards) && s.index < s.cards.length ? s : null;
  } catch {
    return null;
  }
}
