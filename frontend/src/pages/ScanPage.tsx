import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle, Camera, CheckCircle2, ImagePlus, Loader2, Pencil, RefreshCw, ScanText, ShieldCheck, Trash2, Upload, X,
} from "lucide-react";
import { ApiError, api } from "../api/client";
import type { ScanAnalysis } from "../api/types";
import { TopBar } from "../components/AppShell";
import { ImageEditor } from "../components/ImageEditor";
import { Button, Card, ConfirmDialog, IconButton } from "../components/ui";
import { useApp } from "../lib/AppContext";
import { ACCEPTED_TYPES, previewUrl, renderEdited, type CropRect } from "../lib/image";
import ScanReview, { type ReviewGroup } from "./ScanReview";

type Status = "ready" | "processing" | "done" | "error" | "canceled";

interface Pic {
  id: string;
  file: File;
  thumb: string | null;
  rotation: number;
  crop: CropRect | null;
  status: Status;
  error?: string;
  result?: ScanAnalysis;
}

const STATUS_TEXT: Record<Status, string> = { ready: "분석 대기", processing: "분석 중…", done: "분석 완료", error: "실패", canceled: "취소됨" };

export default function ScanPage() {
  const { settings, updateSettings, aiEnabled, toast } = useApp();
  const [pics, setPics] = useState<Pic[]>([]);
  const [maxMb, setMaxMb] = useState(10);
  const [editing, setEditing] = useState<Pic | null>(null);
  const [running, setRunning] = useState(false);
  const [review, setReview] = useState<ReviewGroup[] | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const stopRef = useRef(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const cameraInput = useRef<HTMLInputElement>(null);

  useEffect(() => { api.health().then((h) => setMaxMb(h.max_upload_mb)).catch(() => undefined); }, []);
  useEffect(() => () => abortRef.current?.abort(), []);

  const patch = (id: string, p: Partial<Pic>) => setPics((list) => list.map((x) => (x.id === id ? { ...x, ...p } : x)));

  const addFiles = useCallback(async (files: FileList | File[]) => {
    const accepted: Pic[] = [];
    for (const f of Array.from(files)) {
      if (!ACCEPTED_TYPES.includes(f.type)) { toast(`${f.name}: JPG, PNG, WEBP 이미지만 올릴 수 있습니다.`, "error"); continue; }
      if (f.size > maxMb * 1024 * 1024 * 3) { toast(`${f.name}: 파일이 너무 큽니다.`, "error"); continue; }
      accepted.push({ id: crypto.randomUUID(), file: f, thumb: null, rotation: 0, crop: null, status: "ready" });
    }
    if (!accepted.length) return;
    setPics((list) => [...list, ...accepted]);
    for (const p of accepted) {
      previewUrl(p.file, 0, null, 400).then((u) => patch(p.id, { thumb: u }))
        .catch(() => patch(p.id, { status: "error", error: "이미지를 열 수 없습니다." }));
    }
  }, [maxMb, toast]);

  const applyEdit = async (rotation: number, crop: CropRect | null) => {
    if (!editing) return;
    const id = editing.id;
    setEditing(null);
    patch(id, { rotation, crop, status: "ready", result: undefined, error: undefined });
    const thumb = await previewUrl(editing.file, rotation, crop, 400).catch(() => null);
    patch(id, { thumb });
  };

  const analyzeOne = async (p: Pic): Promise<boolean> => {
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    patch(p.id, { status: "processing", error: undefined });
    try {
      const blob = await renderEdited(p.file, p.rotation, p.crop);
      if (blob.size > maxMb * 1024 * 1024) throw new Error(`편집 후에도 ${maxMb}MB를 넘습니다. 영역을 잘라 크기를 줄여 주세요.`);
      const result = await api.scanAnalyze(blob, p.file.name, ctrl.signal);
      patch(p.id, { status: "done", result });
      return true;
    } catch (e) {
      const canceled = e instanceof ApiError && e.status === -1;
      patch(p.id, { status: canceled ? "canceled" : "error", error: e instanceof Error ? e.message : "분석에 실패했습니다." });
      return false;
    } finally {
      abortRef.current = null;
    }
  };

  const analyzeAll = async (targets?: Pic[]) => {
    const queue = (targets ?? pics).filter((p) => p.status !== "done" && p.status !== "processing");
    if (!queue.length) return;
    setRunning(true);
    stopRef.current = false;
    let ok = 0;
    for (const p of queue) {
      if (stopRef.current) break;
      if (await analyzeOne(p)) ok++;
    }
    setRunning(false);
    if (ok) toast(`${ok}장 분석을 마쳤습니다. 결과를 검토해 주세요.`);
  };

  const cancel = () => { stopRef.current = true; abortRef.current?.abort(); };

  const done = pics.filter((p) => p.status === "done" && p.result);
  const processedCount = pics.filter((p) => ["done", "error", "canceled"].includes(p.status)).length;

  const openReview = () => {
    setReview(done.map((p) => ({ scanId: p.result!.scan_id, fileName: p.file.name, thumb: p.thumb, note: p.result!.image_note,
      isVocab: p.result!.is_vocabulary_image, items: p.result!.items })));
  };

  if (review) {
    return <ScanReview groups={review} onBack={() => setReview(null)} onFinished={() => { setReview(null); setPics([]); }} />;
  }

  const needNotice = !settings.ai_notice_acknowledged;

  return (
    <div>
      <TopBar title="AI 사진 스캔" back="/collect" actions={pics.length > 0 && !running ? (
        <IconButton label="모두 지우기" onClick={() => setConfirmClear(true)}><Trash2 className="size-5" /></IconButton>
      ) : undefined} />
      <div className="p-4 space-y-3">
        {aiEnabled === false && (
          <Card className="p-4 text-sm border-berry/40 bg-berry/5">
            <p className="font-medium text-berry flex items-center gap-1"><AlertCircle className="size-4" />AI 기능이 꺼져 있습니다</p>
            <p className="text-muted mt-1">backend/.env 에 GEMINI_API_KEY 를 넣고 서버를 다시 시작하면 사진 분석을 쓸 수 있습니다.
              그동안은 <Link to="/words/new" className="text-leaf-600 underline">직접 추가</Link>로 단어를 저장해 주세요.</p>
          </Card>
        )}

        <Card className={`p-4 text-sm ${needNotice ? "border-sun/50 bg-sun/5" : ""}`}>
          <p className="font-medium flex items-center gap-1.5"><ShieldCheck className="size-4 text-leaf-600" />외부 AI 전송 안내</p>
          <p className="text-muted mt-1 leading-relaxed">
            분석을 시작하면 선택한 이미지(편집·축소된 사본)가 Google Gemini API로 전송됩니다. 이미지 속 개인정보가 없는지 확인해 주세요.
            원본 이미지는 기본적으로 이 앱에 저장하지 않습니다{settings.store_scan_images ? " (현재 설정: 저장함)" : ""}.
          </p>
          {needNotice && <Button className="mt-3 w-full h-10" onClick={() => updateSettings({ ai_notice_acknowledged: true })}>확인했습니다</Button>}
        </Card>

        <div
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => { e.preventDefault(); setDragOver(false); addFiles(e.dataTransfer.files); }}
          className={`rounded-2xl border-2 border-dashed p-5 text-center transition-colors ${dragOver ? "border-leaf-500 bg-leaf-50" : "border-line bg-card"}`}>
          <ImagePlus className="size-8 mx-auto text-leaf-500" />
          <p className="font-medium mt-2">단어장 사진을 올려 주세요</p>
          <p className="text-xs text-muted mt-1">JPG·PNG·WEBP, 여러 장 가능 · 인쇄물·표·손글씨 모두 OK<br />PC에서는 여기로 끌어다 놓을 수 있어요</p>
          <div className="grid grid-cols-2 gap-2 mt-4">
            <Button variant="secondary" onClick={() => cameraInput.current?.click()}><Camera className="size-4" />카메라 촬영</Button>
            <Button variant="secondary" onClick={() => fileInput.current?.click()}><Upload className="size-4" />파일 선택</Button>
          </div>
          <input ref={fileInput} type="file" accept={ACCEPTED_TYPES.join(",")} multiple hidden
            onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = ""; }} />
          <input ref={cameraInput} type="file" accept="image/*" capture="environment" hidden
            onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = ""; }} />
        </div>

        {pics.length > 0 && (
          <>
            {running && (
              <div aria-live="polite">
                <div className="flex justify-between text-sm mb-1"><span>분석 진행</span><span className="text-muted">{processedCount}/{pics.length}</span></div>
                <div className="h-2 rounded-full bg-line overflow-hidden">
                  <div className="h-full bg-leaf-500 transition-all" style={{ width: `${(processedCount / pics.length) * 100}%` }} />
                </div>
              </div>
            )}
            <ul className="space-y-2">
              {pics.map((p) => (
                <li key={p.id}>
                  <Card className="p-2.5 flex gap-3 items-center">
                    <div className="size-16 rounded-lg bg-line/50 overflow-hidden shrink-0">
                      {p.thumb ? <img src={p.thumb} alt="" className="size-full object-cover" /> : <Loader2 className="size-5 m-auto mt-5 animate-spin text-muted" />}
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm truncate">{p.file.name}</p>
                      <p className={`text-xs mt-0.5 flex items-center gap-1 ${p.status === "error" ? "text-berry" : p.status === "done" ? "text-leaf-600" : "text-muted"}`}>
                        {p.status === "processing" && <Loader2 className="size-3 animate-spin" />}
                        {p.status === "done" && <CheckCircle2 className="size-3" />}
                        {STATUS_TEXT[p.status]}
                        {p.result && ` · 단어 ${p.result.items.length}개${p.result.cached ? " (이전 분석 결과 재사용)" : ""}`}
                        {(p.rotation || p.crop) && p.status === "ready" ? " · 편집됨" : ""}
                      </p>
                      {p.error && <p className="text-xs text-berry mt-0.5 line-clamp-2">{p.error}</p>}
                    </div>
                    {p.status === "processing" ? (
                      <IconButton label="분석 취소" onClick={cancel}><X className="size-5" /></IconButton>
                    ) : (
                      <div className="flex">
                        {(p.status === "error" || p.status === "canceled") && !running && (
                          <IconButton label="다시 시도" onClick={() => analyzeAll([p])}><RefreshCw className="size-4" /></IconButton>
                        )}
                        <IconButton label="회전·자르기" disabled={running} onClick={() => setEditing(p)}><Pencil className="size-4" /></IconButton>
                        <IconButton label="삭제" disabled={running} onClick={() => setPics((l) => l.filter((x) => x.id !== p.id))}><Trash2 className="size-4" /></IconButton>
                      </div>
                    )}
                  </Card>
                </li>
              ))}
            </ul>

            <div className="sticky bottom-[calc(72px+env(safe-area-inset-bottom))] space-y-2 pt-2">
              {running ? (
                <Button variant="danger" className="w-full" onClick={cancel}><X className="size-4" />분석 취소</Button>
              ) : (
                <>
                  {pics.some((p) => p.status !== "done") && (
                    <Button className="w-full" disabled={!aiEnabled || needNotice} onClick={() => analyzeAll()}>
                      <ScanText className="size-4" />{needNotice ? "안내를 먼저 확인해 주세요" : `분석 시작 (${pics.filter((p) => p.status !== "done").length}장)`}
                    </Button>
                  )}
                  {done.length > 0 && (
                    <Button variant={pics.some((p) => p.status !== "done") ? "secondary" : "primary"} className="w-full" onClick={openReview}>
                      결과 검토하기 (단어 {done.reduce((n, p) => n + (p.result?.items.length ?? 0), 0)}개)
                    </Button>
                  )}
                </>
              )}
            </div>
          </>
        )}
      </div>

      <ImageEditor open={!!editing} file={editing?.file ?? null} rotation={editing?.rotation ?? 0} crop={editing?.crop ?? null}
        onClose={() => setEditing(null)} onApply={applyEdit} />
      <ConfirmDialog open={confirmClear} title="이미지 모두 지우기" message="올린 이미지와 분석 결과를 화면에서 지웁니다. 저장하지 않은 결과는 사라집니다."
        confirmLabel="지우기" danger onCancel={() => setConfirmClear(false)} onConfirm={() => { setPics([]); setConfirmClear(false); }} />
    </div>
  );
}
