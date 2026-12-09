/** 가나·후리가나 유틸 (규칙 기반). */

const KANJI = /[一-鿿㐀-䶿々〆ヶ]/;

export function kataToHira(s: string): string {
  return s.replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60));
}

export function hasKanji(s: string | null | undefined): boolean {
  return !!s && KANJI.test(s);
}

export interface RubySegment { text: string; ruby?: string }

/**
 * 한자 위에 후리가나를 붙이기 위해 표기와 읽기를 정렬한다.
 * 예) 食べる / たべる → [{食,た}, {べる}]
 * 정렬에 실패하면 단어 전체에 읽기를 붙인다.
 */
export function alignFurigana(text: string, reading: string | null | undefined): RubySegment[] {
  if (!reading || !hasKanji(text)) return [{ text }];
  const parts: { text: string; kanji: boolean }[] = [];
  for (const ch of text) {
    const k = KANJI.test(ch);
    const last = parts[parts.length - 1];
    if (last && last.kanji === k) last.text += ch;
    else parts.push({ text: ch, kanji: k });
  }
  const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = "^" + parts.map((p) => (p.kanji ? "(.+?)" : escape(kataToHira(p.text)))).join("") + "$";
  const m = new RegExp(pattern).exec(kataToHira(reading));
  if (!m) return [{ text, ruby: reading }];
  let gi = 1;
  return parts.map((p) => (p.kanji ? { text: p.text, ruby: m[gi++] } : { text: p.text }));
}
