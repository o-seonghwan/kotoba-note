import { useEffect, useRef, useState } from "react";
import { Crop, RotateCcw, RotateCw, Undo2 } from "lucide-react";
import { previewUrl, type CropRect } from "../lib/image";
import { Button, Sheet, Spinner } from "./ui";

/** 회전·영역 자르기 편집기. 드래그로 자를 영역을 지정한다(마우스·터치 모두). */
export function ImageEditor({ open, file, rotation, crop, onClose, onApply }: {
  open: boolean; file: Blob | null; rotation: number; crop: CropRect | null;
  onClose: () => void; onApply: (rotation: number, crop: CropRect | null) => void;
}) {
  const [rot, setRot] = useState(rotation);
  const [rect, setRect] = useState<CropRect | null>(crop);
  const [url, setUrl] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const start = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => { if (open) { setRot(rotation); setRect(crop); } }, [open, rotation, crop]);
  useEffect(() => {
    if (!open || !file) return;
    let alive = true;
    setUrl(null);
    previewUrl(file, rot, null).then((u) => alive && setUrl(u)).catch(() => alive && setUrl(""));
    return () => { alive = false; };
  }, [open, file, rot]);

  const pos = (e: React.PointerEvent) => {
    const r = box.current!.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  };
  const down = (e: React.PointerEvent) => {
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    start.current = pos(e);
    setRect({ ...start.current, w: 0, h: 0 });
  };
  const move = (e: React.PointerEvent) => {
    if (!start.current) return;
    const p = pos(e), s = start.current;
    setRect({ x: Math.min(s.x, p.x), y: Math.min(s.y, p.y), w: Math.abs(p.x - s.x), h: Math.abs(p.y - s.y) });
  };
  const up = () => {
    start.current = null;
    setRect((r) => (r && (r.w < 0.03 || r.h < 0.03) ? null : r));
  };
  const rotate = (d: number) => { setRot((r) => (r + d + 360) % 360); setRect(null); };

  return (
    <Sheet open={open} onClose={onClose} title="이미지 편집"
      footer={<>
        <Button variant="secondary" className="flex-1" onClick={onClose}>취소</Button>
        <Button className="flex-1" onClick={() => onApply(rot, rect)}>적용</Button>
      </>}>
      <p className="text-xs text-muted mb-2 flex items-center gap-1"><Crop className="size-3.5" />단어가 있는 부분을 드래그해 선택하면 그 영역만 분석합니다.</p>
      {url === null ? <Spinner label="이미지 준비 중…" /> : url === "" ? (
        <p className="text-sm text-berry py-6 text-center">이미지를 열 수 없습니다.</p>
      ) : (
        <div ref={box} className="relative select-none touch-none mx-auto w-fit" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
          <img src={url} alt="편집할 이미지" className="max-h-[50vh] w-auto block rounded-lg" draggable={false} />
          {rect && (
            <div className="absolute border-2 border-leaf-500 bg-leaf-500/10 shadow-[0_0_0_9999px_rgba(0,0,0,0.35)] pointer-events-none"
              style={{ left: `${rect.x * 100}%`, top: `${rect.y * 100}%`, width: `${rect.w * 100}%`, height: `${rect.h * 100}%` }} />
          )}
        </div>
      )}
      <div className="flex justify-center gap-2 mt-3">
        <Button variant="secondary" className="h-10" onClick={() => rotate(-90)}><RotateCcw className="size-4" />왼쪽</Button>
        <Button variant="secondary" className="h-10" onClick={() => rotate(90)}><RotateCw className="size-4" />오른쪽</Button>
        <Button variant="ghost" className="h-10" onClick={() => setRect(null)} disabled={!rect}><Undo2 className="size-4" />선택 해제</Button>
      </div>
    </Sheet>
  );
}
