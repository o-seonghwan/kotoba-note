import type {
  BackupItem, CalendarData, Dashboard, ImportPreview, ImportResult, StatsOverview,
  CompareResult, CompareSuggestions, ConjExplain, ConjTable, ConjTarget, QuizOptions, ReadingSummary, ReadingTopic, ReadingView,
  MistakeItem, QuizQuestion, QuizSession, QuizSessionBrief, QuestionType, StudyCard, StudyScope, StudySummary, ErrorType,
  AnalyzeOptions, LyricsAnalysis, LyricsItem, Song, SongDetail, SongSearchResult,
  ScanAction, ScanAnalysis, ScanCommitResult, ScanItem,
  AppSettings, DuplicateMatch, MetaOptions, Source, Tag, WordDetail, WordInput, WordPage, Wordbook,
} from "./types";

/** API 오류 — 화면에 그대로 보여줄 수 있는 한국어 메시지를 담는다. */
export class ApiError extends Error {
  status: number;
  data: unknown;
  /** 서버가 알려 준 오류 종류(예: invite_required) */
  code?: string;
  constructor(status: number, message: string, data?: unknown, code?: string) {
    super(message);
    this.status = status;
    this.data = data;
    this.code = code;
  }
}

export interface AccountInfo {
  id: number; name: string | null; email: string | null; is_admin: boolean;
  has_gemini_key: boolean; gemini_key_hint: string | null; ai_available: boolean; uses_server_key: boolean;
}
export interface AuthStatus {
  auth_mode: "google" | "password" | "none"; auth_required: boolean; authenticated: boolean;
  google_client_id: string | null; user: AccountInfo | null;
}
export interface AdminUser {
  id: number; name: string | null; email: string | null; is_admin: boolean; is_active: boolean;
  created_at: string; last_login_at: string | null; word_count: number; has_gemini_key: boolean;
}
export interface InviteItem {
  id: number; hint: string; note: string | null; max_uses: number; used_count: number;
  expires_at: string | null; created_at: string; state: "active" | "used_up" | "expired" | "revoked"; code?: string;
}

/**
 * 백엔드 주소. 기본은 비워 두고 같은 주소의 /api 를 쓴다
 * (개발: Vite 프록시 → 127.0.0.1:8000 / 클라우드: 같은 서버가 화면과 API를 함께 제공).
 * 화면을 다른 주소에서 열 때만 빌드 변수 VITE_API_BASE 로 백엔드 주소를 넣는다.
 */
export const API_BASE = String(import.meta.env.VITE_API_BASE ?? "").replace(/\/+$/, "");
const OFFLINE_MSG = "서버에 연결할 수 없습니다. 인터넷 연결을 확인하거나, 내 PC에서 쓰는 중이면 백엔드(run.bat)가 실행 중인지 확인해 주세요.";
/** 로그인이 풀렸을 때(세션 만료 등) 앱이 로그인 화면으로 돌아가도록 알리는 이벤트 이름 */
export const UNAUTHORIZED_EVENT = "kotoba:unauthorized";

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    if (init.signal?.aborted) throw new DOMException("aborted", "AbortError");
    res = await fetch(API_BASE + path, {
      ...init,
      headers: init.body instanceof FormData ? init.headers : { "Content-Type": "application/json", ...init.headers },
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw new ApiError(-1, "분석을 취소했습니다.");
    throw new ApiError(0, OFFLINE_MSG);
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (res.status === 401 && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  if (!res.ok) {
    const detail = (data as { detail?: unknown })?.detail;
    let message = `요청을 처리하지 못했습니다. (오류 ${res.status})`;
    if (typeof detail === "string") message = detail;
    else if (detail && typeof detail === "object" && "message" in detail) message = String((detail as { message: string }).message);
    if (res.status === 502 || res.status === 504) message = "서버가 응답하지 않습니다. 백엔드가 실행 중인지 확인해 주세요.";
    throw new ApiError(res.status, message, detail, (data as { code?: string })?.code);
  }
  return data as T;
}

const json = (body: unknown) => JSON.stringify(body);

export function qs(params: Record<string, unknown>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    if (Array.isArray(v)) v.forEach((x) => sp.append(k, String(x)));
    else sp.append(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export interface WordQuery {
  q?: string; search_in?: string; jlpt?: string[]; pos?: string[]; tag_id?: number[]; status?: string[];
  source_id?: number; source_kind?: string; favorite?: boolean; due?: boolean; wordbook_id?: number;
  sort?: string; page?: number; page_size?: number;
}

export const api = {
  authStatus: () => request<AuthStatus>("/api/auth/status"),
  googleLogin: (credential: string, invite_code?: string) =>
    request<{ ok: boolean; user: AccountInfo }>("/api/auth/google", { method: "POST", body: json({ credential, invite_code: invite_code || null }) }),
  account: () => request<AccountInfo>("/api/account"),
  setGeminiKey: (api_key: string) => request<AccountInfo>("/api/account/gemini-key", { method: "PUT", body: json({ api_key }) }),
  deleteGeminiKey: () => request<AccountInfo>("/api/account/gemini-key", { method: "DELETE" }),
  logoutAll: () => request<{ ok: boolean }>("/api/account/logout-all", { method: "POST" }),
  deleteAccount: (confirm: string) => request<{ ok: boolean }>("/api/account/delete", { method: "POST", body: json({ confirm }) }),
  adminUsers: () => request<{ items: AdminUser[] }>("/api/admin/users"),
  adminSetActive: (id: number, is_active: boolean) => request<{ ok: boolean }>(`/api/admin/users/${id}`, { method: "PATCH", body: json({ is_active }) }),
  adminDeleteUser: (id: number, confirm: string) => request<{ ok: boolean }>(`/api/admin/users/${id}/delete`, { method: "POST", body: json({ confirm }) }),
  invites: () => request<{ items: InviteItem[] }>("/api/admin/invites"),
  createInvite: (body: { note?: string; max_uses: number; days: number | null }) => request<InviteItem>("/api/admin/invites", { method: "POST", body: json(body) }),
  revokeInvite: (id: number) => request<void>(`/api/admin/invites/${id}`, { method: "DELETE" }),
  login: (password: string) => request<{ ok: boolean }>("/api/auth/login", { method: "POST", body: json({ password }) }),
  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  health: () => request<{ status: string; ai_enabled: boolean; ai_model: string | null; morph_available: boolean; max_upload_mb: number }>("/api/health"),
  options: () => request<MetaOptions>("/api/meta/options"),

  listWords: (query: WordQuery) => request<WordPage>(`/api/words${qs({ ...query })}`),
  listWordIds: (query: WordQuery) => request<number[]>(`/api/words/ids${qs({ ...query, page: undefined, page_size: undefined, sort: undefined })}`),
  getWord: (id: number) => request<WordDetail>(`/api/words/${id}`),
  createWord: (body: WordInput) => request<WordDetail>("/api/words", { method: "POST", body: json(body) }),
  updateWord: (id: number, body: Partial<WordInput>) => request<WordDetail>(`/api/words/${id}`, { method: "PATCH", body: json(body) }),
  deleteWord: (id: number) => request<void>(`/api/words/${id}`, { method: "DELETE" }),
  checkDuplicates: (body: { surface: string; lemma?: string | null; hiragana?: string | null; pos?: string | null; meanings?: string[] }) =>
    request<{ is_duplicate: boolean; matches: DuplicateMatch[] }>("/api/words/check-duplicates", { method: "POST", body: json(body) }),
  mergeWord: (id: number, action: "keep_existing" | "add_meaning" | "update_existing" | "add_source", word: WordInput, overwrite_user_edits = false) =>
    request<{ word_id: number; added_meanings: number; updated_fields: string[]; skipped_user_fields: string[]; word: WordDetail }>(
      `/api/words/${id}/merge`, { method: "POST", body: json({ action, word, overwrite_user_edits }) }),
  bulk: (body: { word_ids: number[]; action: string; tags?: string[]; wordbook_id?: number }) =>
    request<{ affected: number }>("/api/words/bulk", { method: "POST", body: json(body) }),

  tags: () => request<Tag[]>("/api/tags"),
  createTag: (name: string) => request<Tag>("/api/tags", { method: "POST", body: json({ name }) }),
  renameTag: (id: number, name: string) => request<Tag>(`/api/tags/${id}`, { method: "PATCH", body: json({ name }) }),
  deleteTag: (id: number) => request<void>(`/api/tags/${id}`, { method: "DELETE" }),

  wordbooks: () => request<Wordbook[]>("/api/wordbooks"),
  createWordbook: (name: string, description?: string) => request<Wordbook>("/api/wordbooks", { method: "POST", body: json({ name, description }) }),
  updateWordbook: (id: number, name: string, description?: string | null) => request<Wordbook>(`/api/wordbooks/${id}`, { method: "PATCH", body: json({ name, description }) }),
  deleteWordbook: (id: number) => request<void>(`/api/wordbooks/${id}`, { method: "DELETE" }),

  sources: () => request<Source[]>("/api/sources"),

  scanAnalyze: (file: Blob, name: string, signal?: AbortSignal) => {
    const fd = new FormData();
    fd.append("file", file, name);
    return request<ScanAnalysis>("/api/scan/analyze", { method: "POST", body: fd, signal });
  },
  scanCommit: (items: (Omit<ScanItem, "duplicates" | "suggested_action" | "confidence" | "needs_review" | "review_reasons" | "translation_origin"> & { action: ScanAction; overwrite_user_edits?: boolean })[]) =>
    request<ScanCommitResult>("/api/scan/commit", { method: "POST", body: json({ items }) }),
  scanCheckDuplicates: (items: { client_id: string; surface: string; lemma?: string | null; hiragana?: string | null; pos?: string | null; meanings?: string[] }[]) =>
    request<{ client_id: string; duplicates: ScanItem["duplicates"]; suggested_action: ScanAction; target_word_id: number | null }[]>(
      "/api/scan/check-duplicates", { method: "POST", body: json(items) }),

  songSearch: (q: string) => request<SongSearchResult[]>(`/api/songs/search${qs({ q })}`),
  songs: () => request<Song[]>("/api/songs"),
  createSong: (body: Partial<SongSearchResult> & { title: string; artist?: string }) =>
    request<Song>("/api/songs", { method: "POST", body: json(body) }),
  getSong: (id: number) => request<SongDetail>(`/api/songs/${id}`),
  deleteSong: (id: number) => request<{ deleted: number }>(`/api/songs/${id}`, { method: "DELETE" }),
  lyricsFromTxt: (file: File) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    return request<{ text: string; chars: number; lines: number }>("/api/lyrics/from-txt", { method: "POST", body: fd });
  },
  lyricsFromImage: (file: Blob, name: string) => {
    const fd = new FormData();
    fd.append("file", file, name);
    return request<{ text: string; chars: number; lines: number }>("/api/lyrics/from-image", { method: "POST", body: fd });
  },
  analyzeLyrics: (songId: number, text: string, opts: AnalyzeOptions) =>
    request<LyricsAnalysis>(`/api/songs/${songId}/analyze`, { method: "POST", body: json({ text, ...opts }) }),
  saveSongWords: (songId: number, items: (Omit<LyricsItem, "order" | "context" | "status" | "existing_surface" | "existing_meanings" | "wrong_count"> & { action: "new" | "link" | "skip" })[],
    summary: { total_tokens: number; unique_words: number }, lyrics_source: "paste" | "txt" | "image") =>
    request<{ results: { key: string; status: string; word_id: number | null; message: string | null }[]; summary: Record<string, number>; wordbook_id: number }>(
      `/api/songs/${songId}/save`, { method: "POST", body: json({ items, summary, lyrics_source }) }),

  studySummary: () => request<StudySummary>("/api/study/summary"),
  studyQueue: (scope: StudyScope) => request<{ cards: StudyCard[]; total: number }>("/api/study/queue", { method: "POST", body: json(scope) }),
  studyReview: (body: { word_id: number; rating: number; direction: string; elapsed_ms?: number }) =>
    request<{ word_id: number; status: string; proficiency: number; due: string | null; interval_days: number; intervals: StudyCard["intervals"] }>("/api/study/review", { method: "POST", body: json(body) }),
  createQuiz: (scope: StudyScope, types: QuestionType[], opts: QuizOptions = {}) =>
    request<QuizSession>("/api/quiz/sessions", { method: "POST", body: json({ scope, types, ...opts }) }),
  quizSessions: (unfinished = false, mode: "practice" | "exam" = "practice", limit = 5) =>
    request<QuizSessionBrief[]>(`/api/quiz/sessions${qs({ unfinished, mode, limit })}`),
  getQuiz: (id: number) => request<QuizSession>(`/api/quiz/sessions/${id}`),
  answerQuiz: (id: number, body: { index: number; answer?: string; choice?: number; elapsed_ms?: number }) =>
    request<QuizQuestion>(`/api/quiz/sessions/${id}/answer`, { method: "POST", body: json(body) }),
  finishQuiz: (id: number) => request<QuizSession>(`/api/quiz/sessions/${id}/finish`, { method: "POST" }),
  overrideResult: (resultId: number, is_correct: boolean) =>
    request<{ result_id: number; is_correct: boolean; manually_overridden: boolean; error_type: ErrorType | null }>(
      `/api/quiz/results/${resultId}/override`, { method: "POST", body: json({ is_correct }) }),
  setErrorType: (resultId: number, error_type: ErrorType | null) =>
    request<{ result_id: number; error_type: ErrorType | null }>(`/api/quiz/results/${resultId}`, { method: "PATCH", body: json({ error_type }) }),
  aiReview: (resultId: number) =>
    request<{ result_id: number; verdict: "correct" | "incorrect" | "uncertain"; explanation: string; ai_explanation: string; cached: boolean }>(
      `/api/quiz/results/${resultId}/ai-review`, { method: "POST" }),
  mistakes: (params: { error_type?: ErrorType; unclassified?: boolean; weak_only?: boolean }) =>
    request<MistakeItem[]>(`/api/mistakes${qs({ ...params })}`),

  conjWords: (params: { pos?: string; q?: string }) => request<ConjTarget[]>(`/api/conjugation/words${qs(params)}`),
  conjTable: (wordId: number) => request<ConjTable>(`/api/conjugation/${wordId}`),
  conjExplain: (wordId: number) => request<ConjExplain>(`/api/conjugation/${wordId}/ai-explain`, { method: "POST" }),

  readings: () => request<{ items: ReadingSummary[]; ai_available: boolean; topics: Record<ReadingTopic, string> }>("/api/reading"),
  createReading: (body: { level: string; length: "short" | "medium" | "long"; topic: ReadingTopic; word_count: number; wordbook_id?: number | null }) =>
    request<ReadingView>("/api/reading", { method: "POST", body: json(body) }),
  getReading: (id: number) => request<ReadingView>(`/api/reading/${id}`),
  deleteReading: (id: number) => request<void>(`/api/reading/${id}`, { method: "DELETE" }),
  saveReadingWord: (id: number, body: { lemma: string; reading?: string | null; pos?: string | null; meaning?: string | null; meaning_origin: "ai" | "user"; context?: string | null }) =>
    request<{ word_id: number; created: boolean; surface: string; status: string }>(`/api/reading/${id}/words`, { method: "POST", body: json(body) }),

  compare: (words: string[]) => request<CompareResult>("/api/compare", { method: "POST", body: json({ words }) }),
  compareCached: (words: string[]) => request<CompareResult>("/api/compare/cached", { method: "POST", body: json({ words }) }),
  compareSuggestions: () => request<CompareSuggestions>("/api/compare/suggestions"),

  dashboard: () => request<Dashboard>("/api/dashboard"),
  stats: (days: number, group: "day" | "week" | "month") => request<StatsOverview>(`/api/stats${qs({ days: String(days), group })}`),
  calendar: () => request<CalendarData>("/api/stats/calendar"),
  exportUrl: (format: "csv" | "json" | "anki", wordbook_id?: number | null) => `${API_BASE}/api/export/words${qs({ format, wordbook_id })}`,
  importPreview: (file: File) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    return request<ImportPreview>("/api/import/preview", { method: "POST", body: fd });
  },
  importCommit: (file: File, opts: { duplicate_action: "merge" | "skip"; wordbook_id?: number | null; new_wordbook_name?: string; use_file_wordbooks: boolean }) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    fd.append("duplicate_action", opts.duplicate_action);
    if (opts.wordbook_id) fd.append("wordbook_id", String(opts.wordbook_id));
    if (opts.new_wordbook_name?.trim()) fd.append("new_wordbook_name", opts.new_wordbook_name.trim());
    fd.append("use_file_wordbooks", String(opts.use_file_wordbooks));
    return request<ImportResult>("/api/import/commit", { method: "POST", body: fd });
  },
  backups: () => request<{ supported: boolean; items: BackupItem[]; db_size: number | null; folder: string }>("/api/backups"),
  createBackup: () => request<BackupItem>("/api/backups", { method: "POST" }),
  backupUrl: (name: string) => `${API_BASE}/api/backups/${encodeURIComponent(name)}`,
  deleteBackup: (name: string) => request<void>(`/api/backups/${encodeURIComponent(name)}`, { method: "DELETE" }),
  restoreBackup: (name: string, confirm: string) =>
    request<{ restored_words: number; pre_restore_backup: string }>(`/api/backups/${encodeURIComponent(name)}/restore`, { method: "POST", body: json({ confirm }) }),
  uploadBackup: (file: File, restoreNow: boolean, confirm = "") => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    fd.append("restore_now", String(restoreNow));
    fd.append("confirm", confirm);
    return request<{ saved: string; restored_words?: number; words?: number; pre_restore_backup?: string }>("/api/backups/upload", { method: "POST", body: fd });
  },
  resetWords: (confirm: string) => request<{ deleted_words: number; pre_reset_backup: string }>("/api/reset/words", { method: "POST", body: json({ confirm }) }),
  resetLearning: (confirm: string) => request<{ reset_words: number; pre_reset_backup: string }>("/api/reset/learning", { method: "POST", body: json({ confirm }) }),

  settings: () => request<AppSettings>("/api/settings"),
  saveSettings: (changes: Partial<AppSettings>) => request<AppSettings>("/api/settings", { method: "PUT", body: json(changes) }),
};
