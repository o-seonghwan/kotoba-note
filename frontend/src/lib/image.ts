/** 브라우저에서 이미지 회전·자르기 후 업로드용 Blob 생성. */

export interface CropRect { x: number; y: number; w: number; h: number } // 회전 후 이미지 기준 0~1 비율
export const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_SIDE = 2048;

async function loadBitmap(file: Blob): Promise<ImageBitmap> {
  try {
    return await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw new Error("이미지를 열 수 없습니다. 손상되었거나 지원하지 않는 형식입니다.");
  }
}

/** 회전(0/90/180/270)과 자르기를 적용한 캔버스를 만든다. */
export async function renderCanvas(file: Blob, rotation: number, crop: CropRect | null, maxSide = MAX_SIDE): Promise<HTMLCanvasElement> {
  const bmp = await loadBitmap(file);
  const rot = ((rotation % 360) + 360) % 360;
  const swap = rot === 90 || rot === 270;
  const rw = swap ? bmp.height : bmp.width;
  const rh = swap ? bmp.width : bmp.height;
  // 1) 회전
  const rotated = document.createElement("canvas");
  rotated.width = rw;
  rotated.height = rh;
  const rc = rotated.getContext("2d")!;
  rc.translate(rw / 2, rh / 2);
  rc.rotate((rot * Math.PI) / 180);
  rc.drawImage(bmp, -bmp.width / 2, -bmp.height / 2);
  bmp.close();
  // 2) 자르기 + 축소
  const c = crop && crop.w > 0.02 && crop.h > 0.02 ? crop : { x: 0, y: 0, w: 1, h: 1 };
  const sx = Math.round(c.x * rw), sy = Math.round(c.y * rh), sw = Math.round(c.w * rw), sh = Math.round(c.h * rh);
  const scale = Math.min(1, maxSide / Math.max(sw, sh));
  const out = document.createElement("canvas");
  out.width = Math.max(1, Math.round(sw * scale));
  out.height = Math.max(1, Math.round(sh * scale));
  out.getContext("2d")!.drawImage(rotated, sx, sy, sw, sh, 0, 0, out.width, out.height);
  return out;
}

export async function renderEdited(file: Blob, rotation: number, crop: CropRect | null): Promise<Blob> {
  const canvas = await renderCanvas(file, rotation, crop);
  return new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("이미지를 변환하지 못했습니다."))), "image/jpeg", 0.92));
}

export async function previewUrl(file: Blob, rotation: number, crop: CropRect | null, maxSide = 900): Promise<string> {
  const canvas = await renderCanvas(file, rotation, crop, maxSide);
  return canvas.toDataURL("image/jpeg", 0.85);
}
