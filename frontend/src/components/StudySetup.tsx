import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Layers, ListChecks, X } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { ConjForm, Direction, QuestionType, Song, StudyScope, Wordbook } from "../api/types";
import { useApp } from "../lib/AppContext";
import { POS_LABEL } from "../lib/labels";
import { speechSupported } from "../lib/speech";
import { ADJ_FORM_LABEL, DIRECTION_LABEL, MODE_LABEL, QTYPE_GROUPS, VERB_FORM_LABEL, pickDirection, saveFlash } from "../lib/study";
import { Button, Chip, Field, inputCls } from "./ui";

export type Kind = "flashcard" | "quiz";
export interface Preset { scope?: Partial<StudyScope>; label?: string; kind?: Kind; types?: QuestionType[] }

const COUNTS = [10, 20, 30, 50];
const JLPT = ["N5", "N4", "N3", "N2", "N1", "none"];
const COMMON_POS = ["noun", "verb", "i_adj", "na_adj", "adverb", "expression"];
const TIME_LIMITS = [0, 5, 10, 20, 30];

/** 학습 범위·방향·유형 설정 후 플래시카드 또는 퀴즈를 시작한다. exam=true 면 시험 모드(제한 시간, 정답은 끝난 뒤 공개). */
export function StudySetup({ preset, onStarted, exam = false }: { preset?: Preset; onStarted?: () => void; exam?: boolean }) {
  const nav = useNavigate();
  const { toast, aiEnabled } = useApp();
  const [kind, setKind] = useState<Kind>(exam ? "quiz" : preset?.kind ?? "flashcard");
  const [conjForms, setConjForms] = useState<ConjForm[]>([]);
  const [clozeAi, setClozeAi] = useState(false);
  const [minutes, setMinutes] = useState(exam ? 10 : 0);
  const [scope, setScope] = useState<StudyScope>({
    mode: preset?.scope?.word_ids?.length || preset?.scope?.song_id ? "all" : "mixed",
    limit: 20, shuffle: true, jlpt: [], pos: [], song_filter: "all", ...preset?.scope,
  });
  const [directions, setDirections] = useState<Direction[]>(["jp_ko"]);
  const [types, setTypes] = useState<QuestionType[]>(preset?.types ?? ["mc_meaning", "in_meaning"]);
  const [wordbooks, setWordbooks] = useState<Wordbook[]>([]);
  const [songs, setSongs] = useState<Song[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.wordbooks().then(setWordbooks).catch(() => undefined);
    api.songs().then(setSongs).catch(() => undefined);
  }, []);

  const set = (patch: Partial<StudyScope>) => setScope((s) => ({ ...s, ...patch }));
  const toggle = <T,>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const canSpeak = speechSupported();
  const picked = scope.word_ids?.length ?? 0;

  const start = async () => {
    setBusy(true);
    try {
      if (kind === "flashcard") {
        const { cards } = await api.studyQueue(scope);
        if (!cards.length) {
          toast("조건에 맞는 단어가 없습니다. 학습 범위를 바꿔 보세요.", "info");
          return;
        }
        saveFlash({
          cards, dirs: cards.map((c) => pickDirection(c, directions, canSpeak)), index: 0, directions,
          counts: { 1: 0, 2: 0, 3: 0, 4: 0 }, requeued: {}, label: preset?.label ?? MODE_LABEL[scope.mode],
          startedAt: new Date().toISOString(),
        });
        onStarted?.();
        nav("/study/flashcards");
      } else {
        const s = await api.createQuiz(scope, types, {
          mode: exam ? "exam" : "practice", time_limit_sec: exam && minutes ? minutes * 60 : null,
          conj_forms: types.some((t) => t.startsWith("conj_")) ? conjForms : [], cloze_ai: clozeAi && types.some((t) => t.startsWith("cloze_")),
        });
        if (s.config.cloze_note) toast(s.config.cloze_note, "info");
        onStarted?.();
        nav(`/study/quiz?session=${s.id}`);
      }
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "학습을 시작하지 못했습니다.", "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {!exam && <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="학습 방식">
        {([["flashcard", "플래시카드", Layers], ["quiz", "퀴즈", ListChecks]] as const).map(([k, label, Icon]) => (
          <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => setKind(k)}
            className={`h-14 rounded-xl border flex items-center justify-center gap-2 font-medium ${kind === k ? "border-leaf-500 bg-leaf-50 text-leaf-700" : "border-line bg-card"}`}>
            <Icon className="size-5" aria-hidden />{label}
          </button>
        ))}
      </div>}

      {picked > 0 && (
        <div className="rounded-xl bg-leaf-50 px-3 py-2 text-sm flex items-center gap-2">
          <span className="flex-1">{preset?.label ?? "선택한 단어"} {picked}개만 학습합니다.</span>
          <button type="button" className="text-muted inline-flex items-center gap-0.5" onClick={() => set({ word_ids: [], mode: "mixed" })}>
            <X className="size-4" aria-hidden />해제
          </button>
        </div>
      )}

      <Group title="학습할 단어">
        <div className="flex flex-wrap gap-2">
          {(Object.keys(MODE_LABEL) as StudyScope["mode"][]).map((m) => (
            <Chip key={m} active={scope.mode === m} onClick={() => set({ mode: m })}>{MODE_LABEL[m]}</Chip>
          ))}
        </div>
        {scope.mode === "mixed" && <p className="text-xs text-muted mt-1.5">복습 예정 단어를 먼저 넣고, 남는 자리를 새 단어로 채웁니다.</p>}
        {scope.mode === "weak" && <p className="text-xs text-muted mt-1.5">취약 단어: 오답 2회 이상이면서 최근 정답률 70% 미만(또는 오답 4회 이상·85% 미만)인 단어</p>}
      </Group>

      {picked === 0 && (
        <Group title="범위">
          <div className="space-y-2">
            <Field label="단어장">
              <select className={inputCls} value={scope.wordbook_id ?? ""} onChange={(e) => set({ wordbook_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">전체 단어</option>
                {wordbooks.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.word_count})</option>)}
              </select>
            </Field>
            <Field label="노래">
              <select className={inputCls} value={scope.song_id ?? ""} onChange={(e) => set({ song_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">선택 안 함</option>
                {songs.map((s) => <option key={s.id} value={s.id}>{s.title} — {s.artist} ({s.word_count})</option>)}
              </select>
            </Field>
            {scope.song_id ? (
              <div className="flex flex-wrap gap-2">
                {([["all", "노래 전체"], ["unknown", "모르는 단어"], ["frequent", "자주 나온 단어"], ["wrong", "오답 단어"]] as const).map(([v, l]) => (
                  <Chip key={v} active={scope.song_filter === v} onClick={() => set({ song_filter: v })}>{l}</Chip>
                ))}
              </div>
            ) : null}
          </div>
        </Group>
      )}

      <Group title="JLPT 수준 (추정)">
        <div className="flex flex-wrap gap-2">
          {JLPT.map((j) => <Chip key={j} active={scope.jlpt?.includes(j)} onClick={() => set({ jlpt: toggle(scope.jlpt ?? [], j) })}>{j === "none" ? "미상" : j}</Chip>)}
        </div>
      </Group>

      <Group title="품사">
        <div className="flex flex-wrap gap-2">
          {COMMON_POS.map((p) => <Chip key={p} active={scope.pos?.includes(p)} onClick={() => set({ pos: toggle(scope.pos ?? [], p) })}>{POS_LABEL[p]}</Chip>)}
        </div>
      </Group>

      {kind === "flashcard" ? (
        <Group title="학습 방향 (여러 개 고르면 섞어서 출제)">
          <div className="flex flex-wrap gap-2">
            {(Object.keys(DIRECTION_LABEL) as Direction[]).map((d) => (
              <Chip key={d} active={directions.includes(d)}
                onClick={() => setDirections((cur) => (cur.includes(d) && cur.length === 1 ? cur : toggle(cur, d)))}>
                {DIRECTION_LABEL[d]}
              </Chip>
            ))}
          </div>
          {!canSpeak && directions.includes("audio_meaning") && (
            <p className="text-xs text-berry mt-1.5">이 브라우저는 음성 재생을 지원하지 않아 음성 카드는 다른 방향으로 바뀝니다.</p>
          )}
          <p className="text-xs text-muted mt-1.5">단어에 없는 정보가 필요한 방향(예: 한자가 없는 단어의 한자→히라가나)은 그 단어에서 다른 방향으로 바뀝니다.</p>
        </Group>
      ) : (
        <Group title="문제 유형 (여러 개 고르면 섞어서 출제)">
          <div className="space-y-2">
            {QTYPE_GROUPS.map((g) => (
              <div key={g.title}>
                <p className="text-xs text-muted mb-1">{g.title}</p>
                <div className="flex flex-wrap gap-2">
                  {g.types.map((t) => (
                    <Chip key={t.value} active={types.includes(t.value)}
                      onClick={() => setTypes((cur) => (cur.includes(t.value) && cur.length === 1 ? cur : toggle(cur, t.value)))}>
                      {t.label}
                    </Chip>
                  ))}
                </div>
              </div>
            ))}
          </div>
          {types.some((t) => t.startsWith("conj_")) && (
            <div className="mt-3 rounded-xl bg-leaf-50/60 p-3">
              <p className="text-xs text-muted mb-1.5">출제할 활용형 (아무것도 고르지 않으면 전체) · 동사·형용사만 출제됩니다</p>
              <div className="flex flex-wrap gap-1.5">
                {(Object.entries({ ...VERB_FORM_LABEL, ...ADJ_FORM_LABEL }) as [ConjForm, string][]).map(([f, l]) => (
                  <Chip key={f} active={conjForms.includes(f)} onClick={() => setConjForms((c) => toggle(c, f))}>{l}</Chip>
                ))}
              </div>
            </div>
          )}
          {types.some((t) => t.startsWith("cloze_")) && (
            <div className="mt-3 rounded-xl bg-leaf-50/60 p-3 text-sm">
              <p className="text-xs text-muted">단어장에 저장된 예문으로 빈칸을 만듭니다. 예문이 없는 단어는 건너뜁니다.</p>
              {aiEnabled ? (
                <label className="flex items-start gap-2 mt-2">
                  <input type="checkbox" className="size-4 mt-0.5 accent-[var(--color-leaf-500)]" checked={clozeAi} onChange={(e) => setClozeAi(e.target.checked)} />
                  <span>예문이 없는 단어는 AI로 문장 만들기 (최대 15개)
                    <span className="block text-xs text-muted">단어·뜻을 Gemini로 보냅니다. 문장 검사와 AI 검증을 통과한 문장만 씁니다.</span></span>
                </label>
              ) : <p className="text-xs text-muted mt-1">AI가 꺼져 있어 AI 예문 생성은 쓸 수 없습니다.</p>}
            </div>
          )}
        </Group>
      )}

      {exam && (
        <Group title="제한 시간">
          <div className="flex flex-wrap gap-2 items-center">
            {TIME_LIMITS.map((m) => <Chip key={m} active={minutes === m} onClick={() => setMinutes(m)}>{m ? `${m}분` : "없음"}</Chip>)}
            <input type="number" min={1} max={120} aria-label="제한 시간(분) 직접 입력" className={`${inputCls} !w-20 !h-9`}
              value={minutes || ""} placeholder="분" onChange={(e) => setMinutes(Math.min(120, Math.max(0, Number(e.target.value) || 0)))} />
          </div>
          <p className="text-xs text-muted mt-1.5">시험 중에는 정답·오답을 보여 주지 않고, 끝난 뒤 결과 분석과 해설을 보여 줍니다. 시간이 지나면 자동으로 끝납니다.</p>
        </Group>
      )}

      <Group title="문제 수 · 순서">
        <div className="flex flex-wrap gap-2 items-center">
          {COUNTS.map((n) => <Chip key={n} active={scope.limit === n} onClick={() => set({ limit: n })}>{n}개</Chip>)}
          <input type="number" min={1} max={200} aria-label="직접 입력" className={`${inputCls} !w-24 !h-9`}
            value={scope.limit} onChange={(e) => set({ limit: Math.min(200, Math.max(1, Number(e.target.value) || 1)) })} />
        </div>
        <label className="flex items-center gap-2 mt-3 text-sm">
          <input type="checkbox" className="size-4 accent-[var(--color-leaf-500)]" checked={scope.shuffle} onChange={(e) => set({ shuffle: e.target.checked })} />
          순서 무작위로 섞기
        </label>
      </Group>

      <Button className="w-full" onClick={start} loading={busy}>
        {exam ? "시험 시작" : kind === "flashcard" ? "플래시카드 시작" : "퀴즈 시작"}
      </Button>
    </div>
  );
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="text-sm font-bold mb-2">{title}</h3>
      {children}
    </section>
  );
}
