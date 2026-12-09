/** 일본어 발음 재생 — 브라우저 Web Speech API. 지원하지 않으면 오류 메시지를 돌려준다. */

export function speechSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
}

let voicesCache: SpeechSynthesisVoice[] = [];

export function loadJapaneseVoices(): Promise<SpeechSynthesisVoice[]> {
  if (!speechSupported()) return Promise.resolve([]);
  const pick = () => window.speechSynthesis.getVoices().filter((v) => v.lang.replace("_", "-").toLowerCase().startsWith("ja"));
  const now = pick();
  if (now.length) {
    voicesCache = now;
    return Promise.resolve(now);
  }
  return new Promise((resolve) => {
    const done = () => {
      voicesCache = pick();
      resolve(voicesCache);
    };
    window.speechSynthesis.addEventListener("voiceschanged", done, { once: true });
    setTimeout(done, 1500);
  });
}

export async function speakJapanese(text: string, opts: { rate?: number; voiceURI?: string } = {}): Promise<void> {
  if (!speechSupported()) {
    throw new Error("이 브라우저는 음성 재생을 지원하지 않습니다. Chrome 또는 Edge 최신 버전을 사용해 주세요.");
  }
  const voices = voicesCache.length ? voicesCache : await loadJapaneseVoices();
  if (!voices.length) {
    throw new Error("일본어 음성이 설치되어 있지 않습니다. Windows 설정 → 시간 및 언어 → 음성에서 일본어 음성을 추가해 주세요.");
  }
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "ja-JP";
  u.rate = opts.rate ?? 1;
  u.voice = voices.find((v) => v.voiceURI === opts.voiceURI) ?? voices[0];
  window.speechSynthesis.cancel();
  await new Promise<void>((resolve, reject) => {
    u.onend = () => resolve();
    u.onerror = (e) => (e.error === "interrupted" || e.error === "canceled" ? resolve() : reject(new Error("음성 재생 중 오류가 발생했습니다.")));
    window.speechSynthesis.speak(u);
  });
}
