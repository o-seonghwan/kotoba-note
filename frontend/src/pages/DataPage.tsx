import { useEffect, useRef, useState } from "react";
import { AlertTriangle, ArchiveRestore, Database, Download, FileUp, HardDriveDownload, RotateCcw, Trash2, Upload } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { BackupItem, ImportPreview, ImportResult, ImportStatus, Wordbook } from "../api/types";
import { TopBar } from "../components/AppShell";
import { Button, Card, Chip, ConfirmDialog, ErrorBox, Field, IconButton, inputCls } from "../components/ui";
import { useApp } from "../lib/AppContext";
import { useAuth } from "../lib/auth";

const STATUS_TEXT: Record<ImportStatus, [string, string]> = {
  new: ["새 단어", "text-leaf-600"], duplicate: ["이미 있음", "text-sun"], in_file: ["파일 안 중복", "text-sky"], invalid: ["오류", "text-berry"],
};
const COLUMN_KO: Record<string, string> = {
  surface: "표기", lemma: "기본형", hiragana: "읽기", katakana: "가타카나", kanji: "한자", meanings: "뜻", pos: "품사",
  jlpt_level: "JLPT", examples: "예문", example_translations: "예문 해석", tags: "태그", wordbooks: "단어장", memo: "메모", favorite: "즐겨찾기",
};
const fmtSize = (n: number) => (n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`);
const fmtTime = (iso: string) => iso.replace("T", " ").slice(0, 16);
const reloadSoon = () => setTimeout(() => window.location.reload(), 1200);

/** 데이터 관리 — 내보내기·가져오기·전체 백업/복구·초기화. 삭제·복구·초기화는 확인 문구를 입력해야 진행된다. */
export default function DataPage() {
  const { toast } = useApp();
  const { isAdmin, mode } = useAuth();
  const multi = mode === "google";
  const [wordbooks, setWordbooks] = useState<Wordbook[]>([]);
  useEffect(() => { api.wordbooks().then(setWordbooks).catch(() => undefined); }, []);

  return (
    <div>
      <TopBar title="데이터 관리" back="/more" />
      <div className="p-4 space-y-4">
        <ExportCard wordbooks={wordbooks} />
        <ImportCard wordbooks={wordbooks} onDone={() => api.wordbooks().then(setWordbooks).catch(() => undefined)} toast={toast} />
        {isAdmin && <BackupCard toast={toast} multi={multi} />}
        <ResetCard toast={toast} showBackupName={isAdmin} multi={multi} />
      </div>
    </div>
  );
}

type ToastFn = ReturnType<typeof useApp>["toast"];

function ExportCard({ wordbooks }: { wordbooks: Wordbook[] }) {
  const [wb, setWb] = useState<number | null>(null);
  const { isAdmin } = useAuth();
  const items = [
    ["csv", "CSV", "엑셀·구글 시트에서 열기 (UTF-8)"],
    ["json", "JSON", "모든 정보(예문·관련어·출처) 포함, 다시 가져오기용"],
    ["anki", "Anki용 CSV", "Anki ‘파일 가져오기’로 카드 만들기"],
  ] as const;
  return (
    <Card className="p-4 space-y-3">
      <h2 className="font-bold flex items-center gap-1.5"><Download className="size-4 text-leaf-600" aria-hidden />단어장 내보내기</h2>
      <Field label="내보낼 범위">
        <select className={inputCls} value={wb ?? ""} onChange={(e) => setWb(e.target.value ? Number(e.target.value) : null)}>
          <option value="">전체 단어</option>
          {wordbooks.map((b) => <option key={b.id} value={b.id}>{b.kind === "song" ? "♪ " : ""}{b.name} ({b.word_count})</option>)}
        </select>
      </Field>
      <div className="space-y-2">
        {items.map(([f, l, d]) => (
          <a key={f} href={api.exportUrl(f, wb)} download className="flex items-center gap-3 rounded-xl border border-line px-3 py-2.5 hover:bg-leaf-50">
            <HardDriveDownload className="size-5 text-leaf-600 shrink-0" aria-hidden />
            <span className="flex-1"><span className="font-medium">{l}</span><span className="block text-xs text-muted">{d}</span></span>
          </a>
        ))}
      </div>
      <p className="text-[11px] text-muted">단어 정보만 내보냅니다. {isAdmin ? "복습 일정·퀴즈 기록까지 옮기려면 아래 ‘전체 백업’을 쓰세요." : "복습 일정·퀴즈 기록은 포함되지 않습니다."}</p>
    </Card>
  );
}

function ImportCard({ wordbooks, onDone, toast }: { wordbooks: Wordbook[]; onDone: () => void; toast: ToastFn }) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [pv, setPv] = useState<ImportPreview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dup, setDup] = useState<"merge" | "skip">("merge");
  const [target, setTarget] = useState<string>("");  // "" | "new" | id
  const [newName, setNewName] = useState("");
  const [fileBooks, setFileBooks] = useState(true);
  const [result, setResult] = useState<ImportResult | null>(null);
  const custom = wordbooks.filter((b) => b.kind === "custom");

  const pick = async (f: File | undefined) => {
    if (!f) return;
    setFile(f); setPv(null); setErr(null); setResult(null); setBusy(true);
    setNewName(f.name.replace(/\.[^.]+$/, "").slice(0, 100));
    try { setPv(await api.importPreview(f)); } catch (e) { setErr(e instanceof ApiError ? e.message : "파일을 읽지 못했습니다."); } finally { setBusy(false); }
  };
  const commit = async () => {
    if (!file) return;
    setBusy(true);
    try {
      const r = await api.importCommit(file, { duplicate_action: dup, use_file_wordbooks: fileBooks,
        wordbook_id: target && target !== "new" ? Number(target) : null, new_wordbook_name: target === "new" ? newName : undefined });
      setResult(r); setPv(null); setFile(null);
      if (input.current) input.current.value = "";
      toast(`가져오기 완료: 새 단어 ${r.created}개${r.merged ? `, 기존 단어에 합침 ${r.merged}개` : ""}`);
      onDone();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "가져오지 못했습니다.", "error");
    } finally { setBusy(false); }
  };

  const saveable = pv ? pv.counts.new + pv.counts.in_file + (dup === "merge" ? pv.counts.duplicate : 0) : 0;
  return (
    <Card className="p-4 space-y-3">
      <h2 className="font-bold flex items-center gap-1.5"><FileUp className="size-4 text-leaf-600" aria-hidden />단어장 가져오기 (CSV·JSON)</h2>
      <p className="text-xs text-muted leading-relaxed">첫 줄에 열 이름이 있어야 합니다. 예: <code>표기,읽기,뜻,품사,JLPT,예문,태그</code> — 뜻·태그가 여러 개면 <code>;</code>로 나눕니다.
        UTF-8 권장(엑셀 기본 CP949도 읽습니다). 이 앱에서 내보낸 CSV·JSON·Anki 파일도 그대로 가져올 수 있습니다.</p>
      <input ref={input} type="file" accept=".csv,.tsv,.txt,.json,text/csv,application/json" className="sr-only" id="import-file"
        onChange={(e) => pick(e.target.files?.[0])} />
      <label htmlFor="import-file" className="flex items-center justify-center gap-2 h-11 rounded-xl border border-dashed border-leaf-300 text-leaf-600 cursor-pointer hover:bg-leaf-50">
        <Upload className="size-4" aria-hidden />{file ? file.name : "파일 고르기"}
      </label>
      {busy && !pv && <p className="text-sm text-muted">파일을 검사하는 중…</p>}
      {err && <ErrorBox message={err} />}

      {pv && (
        <div className="space-y-3">
          <div className="grid grid-cols-4 gap-1.5 text-center">
            {(Object.keys(STATUS_TEXT) as ImportStatus[]).map((k) => (
              <div key={k} className="rounded-xl bg-paper p-2"><p className={`text-lg font-bold ${STATUS_TEXT[k][1]}`}>{pv.counts[k]}</p><p className="text-[11px] text-muted">{STATUS_TEXT[k][0]}</p></div>
            ))}
          </div>
          <p className="text-xs text-muted">{pv.format.toUpperCase()} · {pv.encoding} · 인식한 열: {pv.columns.map((c) => COLUMN_KO[c] ?? c).join(", ")}
            {pv.ignored_columns.length > 0 && <> · <span className="text-sun">무시한 열: {pv.ignored_columns.join(", ")}</span></>}</p>
          <ul className="max-h-60 overflow-y-auto divide-y divide-line rounded-xl border border-line text-sm">
            {pv.items.map((it) => (
              <li key={it.line} className="px-3 py-2 flex gap-2">
                <span className="text-xs text-muted w-9 shrink-0 pt-0.5">{it.line}행</span>
                <div className="flex-1 min-w-0">
                  <p className="truncate"><span className="jp" lang="ja">{it.surface ?? "(비어 있음)"}</span>{it.hiragana && <span className="text-muted text-xs"> {it.hiragana}</span>}
                    {it.meanings.length > 0 && <span className="text-muted"> · {it.meanings.join("; ")}</span>}</p>
                  {it.message && <p className="text-xs text-muted">{it.status === "duplicate" ? `기존 ‘${it.existing_surface}’ — ` : ""}{it.message}</p>}
                </div>
                <span className={`text-xs shrink-0 font-medium ${STATUS_TEXT[it.status][1]}`}>{STATUS_TEXT[it.status][0]}</span>
              </li>
            ))}
          </ul>
          {pv.truncated && <p className="text-xs text-muted">처음 500행만 보여 줍니다. 저장은 파일 전체에 적용됩니다.</p>}

          <Field label="이미 있는 단어는">
            <div className="flex gap-2">
              <Chip active={dup === "merge"} onClick={() => setDup("merge")}>새 뜻·예문·태그만 추가</Chip>
              <Chip active={dup === "skip"} onClick={() => setDup("skip")}>건너뛰기</Chip>
            </div>
          </Field>
          <p className="text-[11px] text-muted -mt-1">기존 단어의 표기·읽기·내가 고친 값은 바꾸지 않습니다.</p>
          <Field label="넣을 단어장 (선택)">
            <select className={inputCls} value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="">넣지 않음</option>
              <option value="new">새 단어장 만들기…</option>
              {custom.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          </Field>
          {target === "new" && <input className={inputCls} value={newName} onChange={(e) => setNewName(e.target.value)} maxLength={100} aria-label="새 단어장 이름" placeholder="단어장 이름" />}
          {pv.items.some((i) => i.wordbooks.length) && (
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-[var(--color-leaf-500)]" checked={fileBooks} onChange={(e) => setFileBooks(e.target.checked)} />
              파일의 ‘단어장’ 열대로 단어장을 만들고 넣기</label>
          )}
          <div className="flex gap-2">
            <Button variant="secondary" className="flex-1" onClick={() => { setPv(null); setFile(null); if (input.current) input.current.value = ""; }}>취소</Button>
            <Button className="flex-1" loading={busy} disabled={!saveable || (target === "new" && !newName.trim())} onClick={commit}>{saveable}개 저장</Button>
          </div>
          {pv.counts.invalid > 0 && <p className="text-xs text-berry">오류 행 {pv.counts.invalid}개는 저장하지 않습니다.</p>}
        </div>
      )}

      {result && (
        <div className="rounded-xl bg-leaf-50 p-3 text-sm space-y-1" role="status">
          <p className="font-medium">가져오기 결과</p>
          <p>새로 저장 {result.created} · 기존 단어에 합침 {result.merged} · 건너뜀 {result.skipped} · 오류 {result.invalid}</p>
          {result.errors.length > 0 && (
            <details><summary className="cursor-pointer text-xs text-berry">오류 행 보기</summary>
              <ul className="text-xs mt-1 space-y-0.5">{result.errors.map((e) => <li key={e.line}>{e.line}행: {e.message}</li>)}</ul></details>
          )}
        </div>
      )}
    </Card>
  );
}

function BackupCard({ toast, multi }: { toast: ToastFn; multi: boolean }) {
  const [data, setData] = useState<{ supported: boolean; items: BackupItem[]; db_size: number | null; folder: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [restore, setRestore] = useState<BackupItem | null>(null);
  const [del, setDel] = useState<BackupItem | null>(null);
  const [upload, setUpload] = useState<File | null>(null);
  const upInput = useRef<HTMLInputElement>(null);

  const load = () => { setErr(null); api.backups().then(setData).catch((e) => setErr(e instanceof ApiError ? e.message : "백업 목록을 불러오지 못했습니다.")); };
  useEffect(load, []);

  const create = async () => {
    setBusy(true);
    try { const b = await api.createBackup(); toast(`백업했습니다: ${b.name}`); load(); }
    catch (e) { toast(e instanceof ApiError ? e.message : "백업하지 못했습니다.", "error"); } finally { setBusy(false); }
  };
  const doRestore = async (phrase: string) => {
    if (!restore) return;
    setBusy(true);
    try {
      const r = await api.restoreBackup(restore.name, phrase);
      toast(`복구했습니다(단어 ${r.restored_words}개). 복구 전 데이터는 ${r.pre_restore_backup}에 보관했습니다.`);
      setRestore(null); reloadSoon();
    } catch (e) { toast(e instanceof ApiError ? e.message : "복구하지 못했습니다.", "error"); } finally { setBusy(false); }
  };
  const doUpload = async (phrase: string) => {
    if (!upload) return;
    setBusy(true);
    try {
      const r = await api.uploadBackup(upload, true, phrase);
      toast(`올린 백업으로 복구했습니다(단어 ${r.restored_words ?? 0}개). 복구 전 데이터는 ${r.pre_restore_backup}에 보관했습니다.`);
      setUpload(null); reloadSoon();
    } catch (e) { toast(e instanceof ApiError ? e.message : "복구하지 못했습니다.", "error"); } finally { setBusy(false); if (upInput.current) upInput.current.value = ""; }
  };
  const doDelete = async () => {
    if (!del) return;
    setBusy(true);
    try { await api.deleteBackup(del.name); toast("백업 파일을 삭제했습니다."); setDel(null); load(); }
    catch (e) { toast(e instanceof ApiError ? e.message : "삭제하지 못했습니다.", "error"); } finally { setBusy(false); }
  };

  return (
    <Card className="p-4 space-y-3">
      <h2 className="font-bold flex items-center gap-1.5"><Database className="size-4 text-leaf-600" aria-hidden />전체 백업·복구{multi && <span className="text-xs font-normal text-muted">(관리자 전용 · 모든 사용자 데이터)</span>}</h2>
      {err ? <ErrorBox message={err} onRetry={load} /> : !data ? <p className="text-sm text-muted">불러오는 중…</p> : !data.supported ? (
        <p className="text-sm text-muted">현재 데이터베이스는 SQLite가 아니어서 화면에서 백업할 수 없습니다. DB 도구로 백업해 주세요.</p>
      ) : (
        <>
          <p className="text-xs text-muted leading-relaxed">단어·학습 기록·설정을 모두 담은 DB 파일을 <code>{data.folder}</code> 폴더에 만듭니다
            {data.db_size != null && ` (현재 ${fmtSize(data.db_size)})`}. 컴퓨터 고장에 대비해 내려받아 다른 곳에도 보관하세요.</p>
          <Button className="w-full" loading={busy && !restore && !upload && !del} onClick={create}><ArchiveRestore className="size-4" aria-hidden />지금 백업</Button>
          {data.items.length === 0 ? <p className="text-sm text-muted">백업 파일이 없습니다.</p> : (
            <ul className="divide-y divide-line rounded-xl border border-line">
              {data.items.map((b) => (
                <li key={b.name} className="flex items-center gap-1 pl-3 pr-1 py-1.5">
                  <div className="flex-1 min-w-0">
                    <p className="text-sm truncate">{fmtTime(b.created_at)} <span className="text-muted">· {fmtSize(b.size)}</span></p>
                    <p className="text-[11px] text-muted truncate">{b.kind_label}</p>
                  </div>
                  <a href={api.backupUrl(b.name)} download className="size-10 inline-flex items-center justify-center rounded-full hover:bg-leaf-50" aria-label={`${b.name} 내려받기`} title="내려받기">
                    <Download className="size-4" aria-hidden /></a>
                  <IconButton label={`${b.name}로 복구`} onClick={() => setRestore(b)}><RotateCcw className="size-4" /></IconButton>
                  <IconButton label={`${b.name} 삭제`} onClick={() => setDel(b)}><Trash2 className="size-4 text-berry" /></IconButton>
                </li>
              ))}
            </ul>
          )}
          <input ref={upInput} id="backup-upload" type="file" accept=".db,application/octet-stream" className="sr-only" onChange={(e) => setUpload(e.target.files?.[0] ?? null)} />
          <label htmlFor="backup-upload" className="flex items-center justify-center gap-2 h-11 rounded-xl border border-dashed border-line text-sm cursor-pointer hover:bg-leaf-50">
            <Upload className="size-4" aria-hidden />내려받아 둔 백업 파일(.db)로 복구…
          </label>
        </>
      )}
      <TypedConfirm open={!!restore} phrase="복구" busy={busy} title="이 백업으로 복구할까요?" onCancel={() => setRestore(null)} onConfirm={doRestore}
        message={<>현재 모든 데이터가 <b>{restore && fmtTime(restore.created_at)}</b> 백업 내용으로 바뀝니다. 지금 데이터는 복구 전에 자동으로 백업해 둡니다.</>} />
      <TypedConfirm open={!!upload} phrase="복구" busy={busy} title="올린 파일로 복구할까요?" onCancel={() => { setUpload(null); if (upInput.current) upInput.current.value = ""; }} onConfirm={doUpload}
        message={<>‘{upload?.name}’을(를) 검사한 뒤 현재 모든 데이터를 이 파일 내용으로 바꿉니다. 지금 데이터는 복구 전에 자동으로 백업해 둡니다.</>} />
      <ConfirmDialog open={!!del} danger title="백업 파일 삭제" confirmLabel="삭제" loading={busy} onCancel={() => setDel(null)} onConfirm={doDelete}
        message={`${del ? fmtTime(del.created_at) : ""} 백업 파일을 삭제할까요? 삭제한 백업 파일은 되돌릴 수 없습니다.`} />
    </Card>
  );
}

function ResetCard({ toast, showBackupName, multi }: { toast: ToastFn; showBackupName: boolean; multi: boolean }) {
  const kept = (name: string) => (showBackupName ? ` 초기화 전 데이터는 ${name}에 보관했습니다.` : "");
  const [which, setWhich] = useState<null | "words" | "learning">(null);
  const [busy, setBusy] = useState(false);
  const run = async (phrase: string) => {
    setBusy(true);
    try {
      if (which === "words") {
        const r = await api.resetWords(phrase);
        toast(`단어 ${r.deleted_words}개를 지웠습니다.${kept(r.pre_reset_backup)}`);
      } else {
        const r = await api.resetLearning(phrase);
        toast(`학습 기록을 지웠습니다(학습했던 단어 ${r.reset_words}개).${kept(r.pre_reset_backup)}`);
      }
      setWhich(null); reloadSoon();
    } catch (e) { toast(e instanceof ApiError ? e.message : "초기화하지 못했습니다.", "error"); } finally { setBusy(false); }
  };
  return (
    <Card className="p-4 space-y-3 border-berry/30">
      <h2 className="font-bold flex items-center gap-1.5 text-berry"><AlertTriangle className="size-4" aria-hidden />초기화</h2>
      <p className="text-xs text-muted">두 기능은 서로 다릅니다. {multi ? "내 데이터만 지우며 다른 사용자에게는 영향이 없습니다. 실행 전에 서버가 자동으로 백업합니다(되돌리려면 관리자에게 문의)." : "실행 전에 현재 데이터를 자동으로 백업하므로 위 목록에서 되돌릴 수 있습니다."}</p>
      <div className="rounded-xl border border-line p-3 space-y-2">
        <p className="font-medium text-sm">학습 기록 초기화</p>
        <p className="text-xs text-muted">복습 일정·플래시카드/퀴즈/시험 기록·날짜별 학습량·숙련도를 지웁니다. <b>단어·단어장·태그는 그대로</b> 남습니다.</p>
        <Button variant="secondary" className="w-full text-berry" onClick={() => setWhich("learning")}>학습 기록 초기화…</Button>
      </div>
      <div className="rounded-xl border border-line p-3 space-y-2">
        <p className="font-medium text-sm">단어장 초기화</p>
        <p className="text-xs text-muted">모든 단어와 단어장·태그·출처·노래 목록·스캔 기록을 지웁니다. 단어에 딸린 복습 상태와 퀴즈 결과도 함께 지워집니다. 설정은 남습니다.</p>
        <Button variant="danger" className="w-full" onClick={() => setWhich("words")}>단어장 초기화…</Button>
      </div>
      <TypedConfirm open={!!which} busy={busy} phrase={which === "words" ? "단어장 초기화" : "학습 기록 초기화"}
        title={which === "words" ? "단어장을 초기화할까요?" : "학습 기록을 초기화할까요?"} onCancel={() => setWhich(null)} onConfirm={run}
        message={which === "words" ? "모든 단어와 단어장이 삭제됩니다." : "모든 단어가 ‘미학습’ 상태로 돌아가고 학습 통계가 비워집니다."} />
    </Card>
  );
}

/** 확인 문구를 그대로 입력해야 실행되는 위험 작업 확인 창 */
export function TypedConfirm({ open, title, message, phrase, busy, onConfirm, onCancel }: {
  open: boolean; title: string; message: React.ReactNode; phrase: string; busy: boolean; onConfirm: (p: string) => void; onCancel: () => void;
}) {
  const [text, setText] = useState("");
  useEffect(() => { if (open) setText(""); }, [open]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-6" role="alertdialog" aria-modal="true" aria-label={title}>
      <div className="absolute inset-0 bg-black/40" onClick={onCancel} />
      <form className="relative w-full max-w-[360px] bg-card rounded-2xl p-5 shadow-xl space-y-3" onSubmit={(e) => { e.preventDefault(); if (text.trim() === phrase) onConfirm(text.trim()); }}>
        <h2 className="text-lg font-bold">{title}</h2>
        <div className="text-sm text-muted leading-relaxed">{message}</div>
        <label className="block text-sm">계속하려면 <b className="text-berry">{phrase}</b>를 입력하세요.
          <input className={`${inputCls} mt-1`} value={text} onChange={(e) => setText(e.target.value)} autoFocus aria-label="확인 문구" autoComplete="off" />
        </label>
        <div className="flex gap-2">
          <Button type="button" variant="secondary" className="flex-1" onClick={onCancel}>취소</Button>
          <Button type="submit" variant="danger" className="flex-1" loading={busy} disabled={text.trim() !== phrase}>실행</Button>
        </div>
      </form>
    </div>
  );
}
