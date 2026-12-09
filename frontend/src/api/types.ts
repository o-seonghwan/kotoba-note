export type Origin = "user" | "image" | "lyrics" | "ai" | "import" | "rule";
export type Status = "unlearned" | "started" | "learning" | "review_needed" | "mastered";

export interface TagRef { id: number; name: string; color?: string | null }
export interface SourceRef { id: number; kind: string; title: string }

export interface WordListItem {
  id: number;
  surface: string;
  lemma: string;
  kanji: string | null;
  hiragana: string | null;
  katakana: string | null;
  pos: string;
  jlpt_level: string | null;
  meanings: string[];
  tags: TagRef[];
  sources: SourceRef[];
  favorite: boolean;
  status: Status;
  proficiency: number;
  study_count: number;
  correct_count: number;
  wrong_count: number;
  streak: number;
  accuracy: number | null;
  last_studied_at: string | null;
  next_review: string | null;
  created_at: string;
}

export interface MeaningDetail { id: number; meaning: string; note: string | null; origin: Origin }
export interface Example { id?: number; sentence: string; translation: string | null; kind: string; origin: Origin }
export interface Relation { id?: number; relation_type: "synonym" | "antonym" | "related" | "collocation"; target_text: string; target_word_id?: number | null; note: string | null; origin: Origin }

export interface WordDetail extends WordListItem {
  verb_group: string | null;
  adjective_type: string | null;
  memo: string | null;
  sense_group: number;
  readings: string[];
  meaning_details: MeaningDetail[];
  examples: Example[];
  relations: Relation[];
  conjugations: { form_type: string; form: string; reading: string | null; origin: Origin }[];
  field_origins: Record<string, Origin>;
  user_edited: string[];
  extra: Record<string, unknown>;
  review: { due: string | null; last_review: string | null; interval_days: number; stability: number | null; difficulty: number | null; last_rating: number | null; reps: number; lapses: number };
  wordbook_ids: number[];
  source_contexts: Record<string, string>;
  updated_at: string;
}

export interface WordPage { items: WordListItem[]; total: number; page: number; page_size: number }

export interface WordInput {
  surface: string;
  lemma?: string | null;
  kanji?: string | null;
  hiragana?: string | null;
  katakana?: string | null;
  pos?: string | null;
  jlpt_level?: string | null;
  verb_group?: string | null;
  adjective_type?: string | null;
  memo?: string | null;
  favorite?: boolean;
  meanings?: { meaning: string; note?: string | null; origin?: Origin }[];
  extra_readings?: string[];
  examples?: Omit<Example, "id">[];
  relations?: Omit<Relation, "id" | "target_word_id">[];
  tags?: string[];
  wordbook_ids?: number[];
  force_separate?: boolean;
}

export type DuplicateAction = "keep_existing" | "add_meaning" | "update_existing" | "add_source" | "save_separate" | "skip";
export interface DuplicateMatch {
  word_id: number; surface: string; lemma: string; hiragana: string | null; pos: string; meanings: string[];
  match_type: string; score: number; reason: string; suggested_action: DuplicateAction;
}

export interface Tag { id: number; name: string; color: string | null; word_count: number }
export interface Wordbook { id: number; name: string; description: string | null; kind: string; song_id: number | null; word_count: number }
export interface Source { id: number; kind: string; title: string; word_count: number }
export interface Option { value: string; label: string }
export interface MetaOptions { pos: Option[]; jlpt: string[]; statuses: Option[] }

export interface AppSettings {
  theme: "light" | "dark" | "system";
  jp_font_scale: number;
  show_furigana: boolean;
  word_view: "card" | "table";
  goal_new_words: number;
  goal_review_words: number;
  goal_listening: number;
  goal_minutes: number;
  store_scan_images: boolean;
  ai_notice_acknowledged: boolean;
  mastery_min_streak: number;
  mastery_min_accuracy: number;
  mastery_min_interval_days: number;
  tts_rate: number;
  tts_voice: string;
}

export type ScanAction = "new" | "keep_existing" | "add_meaning" | "update_existing" | "add_source" | "save_separate" | "skip";

export interface ScanItem {
  client_id: string;
  scan_id: number | null;
  surface: string;
  lemma: string;
  kanji: string | null;
  hiragana: string | null;
  pos: string;
  verb_group: string | null;
  adjective_type: string | null;
  jlpt_level: string | null;
  meanings: { meaning: string; origin: Origin }[];
  example_sentence: string | null;
  example_translation: string | null;
  example_origin: Origin | null;
  translation_origin: Origin | null;
  conjugated_form: string | null;
  confidence: number;
  needs_review: boolean;
  review_reasons: string[];
  field_origins: Record<string, Origin>;
  duplicates: DuplicateMatch[];
  suggested_action: ScanAction;
  target_word_id: number | null;
}

export interface ScanAnalysis {
  scan_id: number; file_name: string; model: string; cached: boolean; is_vocabulary_image: boolean;
  image_note: string | null; image_stored: boolean; items: ScanItem[];
}

export interface ScanCommitResult {
  results: { client_id: string; action: ScanAction; status: "created" | "merged" | "skipped" | "duplicate" | "error"; word_id: number | null; message: string | null }[];
  summary: Record<string, number>;
}

// ───── 3단계: 노래 ─────
export type SongStatus = "new" | "registered" | "learning" | "review_needed" | "mastered";

export interface SongSearchResult {
  external_id: string; title: string; artist: string; album: string | null; release_date: string | null;
  artwork_url: string | null; service_url: string | null;
}

export interface Song extends SongSearchResult {
  id: number; external_id: string; lyrics_source: "paste" | "txt" | "image" | null;
  analysis_summary: { total_tokens?: number; unique_words?: number; analyzed_at?: string };
  created_at: string; last_studied_at: string | null;
  word_count: number; mastered: number; learning: number; completion: number;
  already_exists?: boolean;
}

export interface SongWordRow extends WordListItem {
  song_status: SongStatus; occurrences: number; surface_forms: string[]; context_meaning: string | null; importance: number;
}

export interface SongDetail extends Song { wordbook_id: number | null; words: SongWordRow[]; wrong_count: number }

export interface LyricsItem {
  key: string; order: number; lemma: string; kanji: string | null; hiragana: string | null; pos: string;
  verb_group: "godan" | "ichidan" | "irregular" | null; adjective_type: "i" | "na" | null;
  occurrences: number; surface_forms: string[]; context: string | null;
  status: SongStatus; word_id: number | null; existing_surface: string | null; existing_meanings: string[]; wrong_count: number;
  meanings: { meaning: string; origin: Origin }[]; context_meaning: string | null;
  jlpt_level: "N5" | "N4" | "N3" | "N2" | "N1" | null; jlpt_origin: "ai" | "word" | "user" | null; importance: number;
}

export interface LyricsStats {
  total_tokens: number; unique_words: number; registered: number; new: number; mastered: number;
  by_status: Record<SongStatus, number>; registration_rate: number; mastery_rate: number;
  top_words: { lemma: string; hiragana: string | null; occurrences: number }[];
  jlpt_distribution: Record<"N5" | "N4" | "N3" | "N2" | "N1" | "unknown", number>;
}

export interface LyricsAnalysis {
  items: LyricsItem[]; stats: LyricsStats;
  ai: { requested: boolean; used: boolean; cached: boolean; calls: number; error: string | null; truncated: boolean };
}

export interface AnalyzeOptions {
  include_particles: boolean; include_auxiliaries: boolean; include_interjections: boolean; include_proper_nouns: boolean; use_ai: boolean;
}

// ───────── 4단계: 학습·퀴즈·오답 노트 ─────────
export type StudyMode = "mixed" | "due" | "new" | "wrong" | "favorite" | "weak" | "all";
export type Direction = "jp_ko" | "ko_jp" | "kanji_kana" | "kana_kanji" | "audio_meaning" | "example_word";
export type QuestionType =
  | "mc_meaning" | "mc_word" | "mc_reading" | "mc_kanji" | "mc_listen"
  | "in_meaning" | "in_word" | "in_reading" | "in_kanji" | "listen_input"
  | "conj_mc" | "conj_input" | "cloze_mc" | "cloze_input";
export type ConjForm = "masu" | "te" | "ta" | "nai" | "potential" | "passive" | "causative" | "volitional" | "imperative"
  | "conditional" | "negative" | "past" | "past_negative";
export type ErrorType = "meaning" | "reading" | "kanji" | "confusion" | "conjugation" | "listening";

export interface StudyScope {
  mode: StudyMode;
  wordbook_id?: number | null;
  song_id?: number | null;
  song_filter?: "all" | "unknown" | "frequent" | "wrong";
  jlpt?: string[];
  pos?: string[];
  word_ids?: number[];
  limit: number;
  shuffle: boolean;
}

export interface StudyCard {
  id: number; surface: string; lemma: string; kanji: string | null; hiragana: string | null; katakana: string | null;
  readings: string[]; pos: string; jlpt_level: string | null; meanings: string[]; status: Status;
  is_new: boolean; due: string | null;
  example: { blank: string; translation: string | null; sentence: string } | null;
  directions: Direction[];
  intervals: Record<"1" | "2" | "3" | "4", number>;
}

export interface StudySummary {
  due_now: number; due_today: number; new_available: number; total_words: number; weak_count: number; mistake_words: number;
  upcoming: { date: string; count: number }[];
  today: { new_words: number; reviewed_words: number; quiz_questions: number; quiz_correct: number; listening_questions: number; study_seconds: number };
  goals: { goal_new_words: number; goal_review_words: number; goal_listening: number; goal_minutes: number };
}

export interface QuizResultView {
  result_id: number; is_correct: boolean; user_answer: string | null; choice: number | null; correct_choice: number | null;
  correct_answer: string; accepted: string[]; error_type: ErrorType | null; manually_overridden: boolean;
  ai_explanation: string | null; word: { id: number; surface: string; hiragana: string | null; meanings: string[] } | null;
  explanation: string | null;
}

export interface QuizQuestion {
  index: number; type: QuestionType; type_label: string; kind: "mc" | "input"; input_lang: "ja" | "ko" | "any" | null;
  prompt: { text?: string; reading?: string | null; ask?: string; hint?: string | null; audio_text?: string; lang?: string;
    style?: "sentence"; source?: "example" | "ai" };
  choices: string[] | null; answered: boolean; result: QuizResultView | null; word_id: number;
  reveal?: { answer: string; explanation: string | null };
}

export interface QuizAnalysisRow { total: number; answered: number; correct: number }
export interface QuizAnalysis {
  by_type: (QuizAnalysisRow & { type: QuestionType; label: string })[];
  by_pos: (QuizAnalysisRow & { pos: string })[];
  unanswered: number; duration_sec: number | null;
}

export interface QuizSession {
  id: number; mode: "practice" | "exam";
  config: { types?: QuestionType[]; skipped?: number; time_limit_sec?: number | null; cloze_note?: string };
  total: number; answered: number; correct: number | null;
  started_at: string; finished_at: string | null; deadline: string | null; server_now: string;
  questions: QuizQuestion[]; analysis: QuizAnalysis | null;
}

export interface QuizSessionBrief {
  id: number; mode: "practice" | "exam"; total: number; answered: number; correct: number | null; started_at: string;
  finished_at: string | null; types: QuestionType[]; time_limit_sec: number | null; duration_sec: number | null;
}

export interface QuizOptions { mode?: "practice" | "exam"; time_limit_sec?: number | null; conj_forms?: ConjForm[]; cloze_ai?: boolean }

// ───────── 5단계: 활용·독해·비교 ─────────
export interface ConjFormRow { form_type: string; label: string; form: string; reading: string; rule: string; irregular: boolean; accepted: string[] }
export interface ConjTable {
  word: { id: number; surface: string; hiragana: string | null; pos: string; meanings: string[] };
  group: string | null; group_label: string | null; group_rule: string | null; forms: ConjFormRow[]; error: string | null;
  group_source: "user" | "rule";
}
export interface ConjTarget { id: number; surface: string; hiragana: string | null; pos: string; group: string | null; group_label: string; meanings: string[]; status: Status }
export interface ConjExplain { notes: string; exceptions: string[]; corrections: { form_type: string; suggested_form: string; reason_ko: string }[]; cached: boolean }

export type ReadingTopic = "daily" | "travel" | "school" | "work" | "food" | "hobby" | "culture" | "free";
export interface ReadingSummary {
  id: number; title: string; level: string; topic: ReadingTopic; topic_label: string; chars: number; word_count: number;
  created_at: string; last_read_at: string | null; preview: string;
}
export interface ReadingToken { s: string; r?: string; l?: string; p?: string; w?: number }
export interface ReadingView {
  id: number; title: string; level: string; topic: ReadingTopic; topic_label: string; body: string; translation: string | null;
  tokens: ReadingToken[]; words: Record<string, { id: number; surface: string; hiragana: string | null; status: Status; meanings: string[] }>;
  target_word_ids: number[]; glossary: Record<string, { reading: string; meaning: string }>;
  comprehension: { question: string; choices: string[]; answer: number; explanation: string }[];
  cloze: { sentence: string; choices: string[]; answer: number; explanation: string }[];
  created_at: string; last_read_at: string | null;
  report?: { requested: number; used: number; dropped_questions: number };
}

export type Formality = "casual" | "neutral" | "polite" | "formal" | "written";
export interface CompareResult {
  words: { word: string; reading: string; meaning_ko: string; nuance_ko: string; usage_ko: string; frequency_note_ko: string; formality: Formality | null }[];
  difference: string; examples: { word: string; sentence: string; translation_ko: string }[]; mistakes: string[];
  quiz: { sentence: string; choices: string[]; answer: number; translation: string; explanation: string }[];
  cached: boolean; input: string[]; in_wordbook: Record<string, number>;
}
export interface CompareSuggestions {
  from_wordbook: { words: string[]; reason: string }[]; presets: { words: string[]; reason: string }[];
  history: { words: string[]; created_at: string }[]; ai_available: boolean;
}

export interface MistakeItem {
  word: { id: number; surface: string; hiragana: string | null; meanings: string[]; status: Status; pos: string; jlpt_level: string | null };
  wrong_count: number; last_wrong_at: string; recent_results: boolean[]; weak: boolean; recent_accuracy: number | null;
  latest: { result_id: number; question_type: QuestionType; type_label: string; prompt: string; user_answer: string | null;
    correct_answer: string; error_type: ErrorType | null; ai_explanation: string | null; answered_at: string };
}

// ───────── 6단계: 대시보드·통계·가져오기/내보내기·백업 ─────────
export interface WordBrief { id: number; surface: string; hiragana: string | null; status: Status; meaning: string | null; jlpt_level: string | null }
export interface Streak { current: number; longest: number; studied_today: boolean; last_studied: string | null }
export interface GoalItem { key: "new" | "review" | "listening" | "minutes"; label: string; target: number; done: number; rate: number | null }
export interface SongProgressItem { id: number; title: string; artist: string; word_count: number; mastered: number; learning: number; completion: number; last_studied_at?: string }
export interface Dashboard {
  total_words: number; unlearned_words: number; added_today: number; mastered_words: number;
  due_now: number; due_today: number; new_available: number; studied_today: number;
  today: StudySummary["today"] & { study_minutes: number };
  goals: GoalItem[]; goal_rate: number | null; streak: Streak;
  plan: { review: number; new: number; total: number; backlog: boolean; note: string | null };
  recommended: (WordBrief & { reason: "복습 예정" | "신규" })[];
  recent_words: WordBrief[]; recent_songs: SongProgressItem[];
  weak_words: (WordBrief & { recent_accuracy: number; wrong_count: number })[]; weak_count: number;
}
export interface StatsPoint {
  key: string; new_words: number; reviewed_words: number; quiz_questions: number; listening: number; added_words: number;
  study_minutes: number; answers: number; accuracy: number | null;
}
export interface StatsOverview {
  period: { start: string; end: string; days: number; group: "day" | "week" | "month" };
  totals: { studied_days: number; new_words: number; reviewed_words: number; quiz_questions: number; added_words: number;
    study_minutes: number; avg_minutes_per_studied_day: number | null; answers: number; accuracy: number | null };
  series: StatsPoint[];
  mastered: { now: number; points: { date: string; mastered: number }[] };
  quiz_types: { type: string; total: number; correct: number; accuracy: number }[];
  pos: { pos: string; total: number; correct: number; accuracy: number }[];
  wrong_rank: { word_id: number; surface: string; hiragana: string | null; meaning: string | null; wrong: number; attempts: number; status: Status }[];
  streak: Streak;
  status: Record<Status, number>;
  jlpt: { level: string; total: number; mastered: number; learning: number; unlearned: number }[];
  songs: SongProgressItem[];
}
export interface CalendarData { start: string; end: string; days: { date: string; count: number; minutes: number }[] }
export type ImportStatus = "new" | "duplicate" | "in_file" | "invalid";
export interface ImportPreview {
  format: "csv" | "json"; encoding: string; columns: string[]; ignored_columns: string[]; total: number;
  counts: Record<ImportStatus, number>; truncated: boolean;
  items: { line: number; surface: string | null; hiragana: string | null; meanings: string[]; status: ImportStatus; message: string | null;
    existing_id: number | null; existing_surface: string | null; wordbooks: string[] }[];
}
export interface ImportResult { created: number; merged: number; skipped: number; invalid: number; errors: { line: number; message: string }[]; source_id: number | null; wordbook_id: number | null }
export interface BackupItem { name: string; size: number; created_at: string; kind: string; kind_label: string }
