import type { Origin, Status } from "../api/types";

export const POS_LABEL: Record<string, string> = {
  noun: "명사", verb: "동사", i_adj: "い형용사", na_adj: "な형용사", adverb: "부사", pronoun: "대명사",
  particle: "조사", auxiliary: "조동사", conjunction: "접속사", interjection: "감탄사", prenominal: "연체사",
  prefix: "접두사", suffix: "접미사", counter: "조수사", proper_noun: "고유명사", expression: "표현·관용구",
  other: "기타", "": "미분류",
};

export const STATUS_LABEL: Record<Status, string> = {
  unlearned: "미학습", started: "학습 시작", learning: "학습 중", review_needed: "복습 필요", mastered: "암기 완료",
};

export const ORIGIN_LABEL: Record<Origin, string> = {
  user: "직접 입력", image: "이미지 원문", lyrics: "가사 원문", ai: "AI 생성", import: "가져오기", rule: "규칙 계산",
};

export const SOURCE_KIND_LABEL: Record<string, string> = {
  manual: "직접 추가", image: "사진 스캔", song: "노래", import: "가져오기", reading: "독해",
};

export const VERB_GROUP_LABEL: Record<string, string> = { godan: "1그룹(5단)", ichidan: "2그룹(1단)", irregular: "3그룹(불규칙)" };

export const RELATION_LABEL: Record<string, string> = { synonym: "유의어", antonym: "반의어", related: "관련 표현", collocation: "연어" };

export const SORT_OPTIONS = [
  { value: "recent", label: "최근 등록순" },
  { value: "gojuon", label: "五十音順" },
  { value: "proficiency", label: "숙련도 높은순" },
  { value: "proficiency_asc", label: "숙련도 낮은순" },
  { value: "accuracy", label: "정답률 높은순" },
  { value: "accuracy_asc", label: "정답률 낮은순" },
  { value: "wrong", label: "오답 많은순" },
  { value: "due", label: "복습 예정일순" },
];

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso);
  return `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, "0")}.${String(d.getDate()).padStart(2, "0")}`;
}
