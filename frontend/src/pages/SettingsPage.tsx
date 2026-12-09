import { useCallback, useEffect, useState } from "react";
import { ChevronRight, Moon, Pencil, Plus, Sun, Trash2, Monitor } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../api/client";
import type { Tag, Wordbook } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, ConfirmDialog, IconButton, Sheet, inputCls } from "../components/ui";
import { Furigana, SpeakButton } from "../components/word-bits";
import { useApp } from "../lib/AppContext";
import { loadJapaneseVoices, speechSupported } from "../lib/speech";

export default function SettingsPage() {
  const { settings, updateSettings, toast, aiEnabled } = useApp();
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [wordbooks, setWordbooks] = useState<Wordbook[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);
  const [edit, setEdit] = useState<null | { kind: "wordbook" | "tag"; id?: number; name: string }>(null);
  const [del, setDel] = useState<null | { kind: "wordbook" | "tag"; id: number; name: string }>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(() => {
    api.wordbooks().then((b) => setWordbooks(b.filter((x) => x.kind === "custom"))).catch(() => undefined);
    api.tags().then(setTags).catch(() => undefined);
  }, []);
  useEffect(() => { refresh(); loadJapaneseVoices().then(setVoices); }, [refresh]);
  const { hash } = useLocation();
  useEffect(() => { if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: "start" }); }, [hash]);

  const saveEdit = async () => {
    if (!edit || !edit.name.trim()) return;
    setBusy(true);
    try {
      if (edit.kind === "wordbook") await (edit.id ? api.updateWordbook(edit.id, edit.name) : api.createWordbook(edit.name));
      else await (edit.id ? api.renameTag(edit.id, edit.name) : api.createTag(edit.name));
      toast("저장했습니다.");
      setEdit(null);
      refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : "저장하지 못했습니다.", "error");
    } finally { setBusy(false); }
  };
  const confirmDelete = async () => {
    if (!del) return;
    setBusy(true);
    try {
      await (del.kind === "wordbook" ? api.deleteWordbook(del.id) : api.deleteTag(del.id));
      toast("삭제했습니다.");
      setDel(null);
      refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : "삭제하지 못했습니다.", "error");
    } finally { setBusy(false); }
  };

  return (
    <div>
      <TopBar title="설정" back="/more" />
      <div className="p-4 space-y-4">
        <Section title="하루 학습 목표" id="goals">
          <p className="text-xs text-muted pt-1 pb-2">홈 화면의 목표 달성률과 오늘의 학습 계획에 쓰입니다. 복습 예정 단어를 신규 단어보다 먼저 학습하도록 계획합니다. 0이면 그 목표는 계산에서 뺍니다.</p>
          <GoalRow label="신규 단어" unit="개" k="goal_new_words" max={500} />
          <GoalRow label="복습 단어" unit="개" k="goal_review_words" max={2000} />
          <GoalRow label="듣기 퀴즈" unit="문제" k="goal_listening" max={500} />
          <GoalRow label="학습 시간" unit="분" k="goal_minutes" max={600} />
        </Section>
        <Section title="화면">
          <Row label="테마">
            <div className="flex gap-1">
              {([["light", Sun, "라이트"], ["dark", Moon, "다크"], ["system", Monitor, "시스템"]] as const).map(([v, Icon, l]) => (
                <button key={v} onClick={() => updateSettings({ theme: v })} aria-pressed={settings.theme === v}
                  className={`h-9 px-2.5 rounded-lg text-sm inline-flex items-center gap-1 border ${settings.theme === v ? "border-leaf-500 bg-leaf-50 text-leaf-600" : "border-line"}`}>
                  <Icon className="size-4" />{l}
                </button>
              ))}
            </div>
          </Row>
          <Row label="후리가나 표시">
            <Toggle checked={settings.show_furigana} onChange={(v) => updateSettings({ show_furigana: v })} label="후리가나 표시" />
          </Row>
          <div className="py-3">
            <div className="flex justify-between text-sm"><span>일본어 글자 크기</span><span className="text-muted">{Math.round(settings.jp_font_scale * 100)}%</span></div>
            <input type="range" min={0.8} max={1.6} step={0.1} value={settings.jp_font_scale} aria-label="일본어 글자 크기"
              onChange={(e) => updateSettings({ jp_font_scale: Number(e.target.value) })} className="w-full accent-[var(--color-leaf-500)] mt-2" />
            <p className="text-center text-2xl mt-2"><Furigana text="日本語を勉強する" reading="にほんごをべんきょうする" /></p>
          </div>
        </Section>

        <Section title="발음 (Web Speech API)">
          {!speechSupported() ? (
            <p className="text-sm text-berry py-2">이 브라우저는 음성 재생을 지원하지 않습니다. Chrome·Edge 최신 버전을 권장합니다.</p>
          ) : voices.length === 0 ? (
            <p className="text-sm text-muted py-2">일본어 음성이 없습니다. Windows 설정 → 시간 및 언어 → 음성 → 음성 추가에서 ‘일본어’를 설치해 주세요.</p>
          ) : (
            <>
              <Row label="음성">
                <select className="bg-transparent text-sm max-w-[200px]" value={settings.tts_voice} onChange={(e) => updateSettings({ tts_voice: e.target.value })} aria-label="일본어 음성 선택">
                  <option value="">기본 일본어 음성</option>
                  {voices.map((v) => <option key={v.voiceURI} value={v.voiceURI}>{v.name}</option>)}
                </select>
              </Row>
              <Row label={`재생 속도 ${settings.tts_rate.toFixed(1)}x`}>
                <div className="flex items-center gap-1">
                  <input type="range" min={0.5} max={2} step={0.1} value={settings.tts_rate} aria-label="재생 속도"
                    onChange={(e) => updateSettings({ tts_rate: Number(e.target.value) })} className="w-28 accent-[var(--color-leaf-500)]" />
                  <SpeakButton text="こんにちは" size="sm" />
                </div>
              </Row>
            </>
          )}
        </Section>

        <Section title="단어장 관리" action={<IconButton label="단어장 만들기" onClick={() => setEdit({ kind: "wordbook", name: "" })}><Plus className="size-5" /></IconButton>}>
          {wordbooks.length === 0 ? <p className="text-sm text-muted py-2">만든 단어장이 없습니다.</p> : wordbooks.map((b) => (
            <ItemRow key={b.id} name={b.name} count={b.word_count}
              onEdit={() => setEdit({ kind: "wordbook", id: b.id, name: b.name })}
              onDelete={() => setDel({ kind: "wordbook", id: b.id, name: b.name })} />
          ))}
        </Section>

        <Section title="태그 관리" action={<IconButton label="태그 만들기" onClick={() => setEdit({ kind: "tag", name: "" })}><Plus className="size-5" /></IconButton>}>
          {tags.length === 0 ? <p className="text-sm text-muted py-2">태그가 없습니다.</p> : tags.map((t) => (
            <ItemRow key={t.id} name={`#${t.name}`} count={t.word_count}
              onEdit={() => setEdit({ kind: "tag", id: t.id, name: t.name })}
              onDelete={() => setDel({ kind: "tag", id: t.id, name: t.name })} />
          ))}
        </Section>

        <Link to="/data" className="block">
          <Card className="px-4 py-3 flex items-center gap-2 hover:bg-leaf-50">
            <span className="flex-1"><span className="text-sm font-medium block">데이터 관리</span><span className="text-xs text-muted">가져오기·내보내기·백업·복구·초기화</span></span>
            <ChevronRight className="size-5 text-muted" aria-hidden />
          </Card>
        </Link>

        <Section title="AI·개인정보">
          <Row label="AI 기능 상태"><span className={`text-sm ${aiEnabled ? "text-leaf-600" : "text-muted"}`}>{aiEnabled == null ? "확인 중" : aiEnabled ? "사용 가능" : "꺼짐 (API Key 미설정)"}</span></Row>
          <Row label="스캔한 원본 이미지 저장">
            <Toggle checked={settings.store_scan_images} onChange={(v) => updateSettings({ store_scan_images: v })} label="원본 이미지 저장" />
          </Row>
          <p className="text-xs text-muted pb-2">기본값은 저장 안 함입니다. API Key는 서버(.env)에만 보관되며 브라우저로 전송되지 않습니다.</p>
        </Section>

        <Section title="암기 완료 판정 기준">
          <p className="text-sm text-muted leading-relaxed py-1">
            아래 조건을 모두 만족하면 ‘암기 완료’로 표시됩니다. 이후 복습에서 틀리면 다시 ‘복습 필요’로 바뀝니다.
          </p>
          <ul className="text-sm list-disc list-inside py-2 space-y-0.5">
            <li>연속 정답 {settings.mastery_min_streak}회 이상</li>
            <li>최근 정답률 {Math.round(settings.mastery_min_accuracy * 100)}% 이상</li>
            <li>복습 간격 {settings.mastery_min_interval_days}일 이상에서 성공</li>
          </ul>
          <details className="text-sm text-muted pb-2">
            <summary className="cursor-pointer text-ink">숙련도 5단계는 이렇게 정해져요</summary>
            <ol className="list-decimal list-inside mt-1.5 space-y-0.5 leading-relaxed">
              <li>미학습: 아직 한 번도 학습하지 않음</li>
              <li>복습 필요: 마지막 결과가 오답·‘다시’, 복습 예정일이 지남, 또는 최근 정답률 60% 미만</li>
              <li>암기 완료: 위 세 조건을 모두 만족</li>
              <li>학습 시작: 학습 기록 3회 미만</li>
              <li>학습 중: 그 외</li>
            </ol>
            <p className="mt-1.5">숙련도 점수(0~100)는 최근 정답률 40%, 연속 정답 20%, 기억 안정성(FSRS) 25%, 최근 학습일 15%를 합산합니다.
              최근 정답률은 최근 10번의 플래시카드 평가와 퀴즈 결과로 계산합니다.</p>
          </details>
        </Section>
      </div>

      <Sheet open={!!edit} onClose={() => setEdit(null)} title={`${edit?.kind === "tag" ? "태그" : "단어장"} ${edit?.id ? "이름 변경" : "만들기"}`}
        footer={<Button className="flex-1" onClick={saveEdit} loading={busy} disabled={!edit?.name.trim()}>저장</Button>}>
        <input className={inputCls} autoFocus value={edit?.name ?? ""} maxLength={edit?.kind === "tag" ? 50 : 100} aria-label="이름"
          onChange={(e) => setEdit((x) => (x ? { ...x, name: e.target.value } : x))}
          onKeyDown={(e) => e.key === "Enter" && saveEdit()} />
      </Sheet>
      <ConfirmDialog open={!!del} danger confirmLabel="삭제" loading={busy} title={`${del?.kind === "tag" ? "태그" : "단어장"} 삭제`}
        message={`‘${del?.name}’을(를) 삭제할까요? 단어 자체는 통합 단어장에 그대로 남습니다.`}
        onCancel={() => setDel(null)} onConfirm={confirmDelete} />
    </div>
  );
}

function GoalRow({ label, unit, k, max }: { label: string; unit: string; k: "goal_new_words" | "goal_review_words" | "goal_listening" | "goal_minutes"; max: number }) {
  const { settings, updateSettings, toast } = useApp();
  const [v, setV] = useState(String(settings[k]));
  useEffect(() => setV(String(settings[k])), [settings, k]);
  const save = () => {
    const n = Number(v);
    if (!Number.isInteger(n) || n < 0 || n > max) {
      toast(`${label} 목표는 0~${max} 사이 정수로 입력해 주세요.`, "error");
      setV(String(settings[k]));
      return;
    }
    if (n !== settings[k]) updateSettings({ [k]: n });
  };
  return (
    <Row label={label}>
      <span className="inline-flex items-center gap-1.5 text-sm">
        <input type="number" inputMode="numeric" min={0} max={max} value={v} aria-label={`${label} 목표`}
          onChange={(e) => setV(e.target.value)} onBlur={save} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
          className="w-20 h-10 rounded-lg border border-line bg-card px-2 text-right outline-none focus:border-leaf-500" />
        <span className="w-7 text-muted">{unit}</span>
      </span>
    </Row>
  );
}

function Section({ title, children, action, id }: { title: string; children: React.ReactNode; action?: React.ReactNode; id?: string }) {
  return (
    <Card className="px-4 py-2 scroll-mt-16" id={id}>
      <div className="flex items-center justify-between h-10"><h2 className="font-bold text-sm text-muted">{title}</h2>{action}</div>
      <div className="divide-y divide-line">{children}</div>
    </Card>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="flex items-center justify-between py-3 gap-3"><span className="text-sm">{label}</span>{children}</div>;
}

function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button role="switch" aria-checked={checked} aria-label={label} onClick={() => onChange(!checked)}
      className={`w-12 h-7 rounded-full relative transition-colors ${checked ? "bg-leaf-500" : "bg-line"}`}>
      <span className={`absolute top-0.5 size-6 rounded-full bg-white shadow transition-all ${checked ? "left-[22px]" : "left-0.5"}`} />
    </button>
  );
}

function ItemRow({ name, count, onEdit, onDelete }: { name: string; count: number; onEdit: () => void; onDelete: () => void }) {
  return (
    <div className="flex items-center py-1.5">
      <span className="flex-1 text-sm">{name} <span className="text-muted">· {count}개</span></span>
      <IconButton label={`${name} 이름 변경`} onClick={onEdit}><Pencil className="size-4" /></IconButton>
      <IconButton label={`${name} 삭제`} onClick={onDelete}><Trash2 className="size-4 text-berry" /></IconButton>
    </div>
  );
}
