import { createContext, useCallback, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Eye, EyeOff, LockKeyhole } from "lucide-react";
import { ApiError, UNAUTHORIZED_EVENT, api } from "../api/client";
import { Button, Card, ErrorBox, Spinner, inputCls } from "../components/ui";

interface AuthCtx { authRequired: boolean; logout: () => Promise<void> }
const Ctx = createContext<AuthCtx>({ authRequired: false, logout: async () => undefined });
export const useAuth = () => useContext(Ctx);

type State = "checking" | "open" | "login" | "error";

/**
 * 로그인 관문 — 서버에 비밀번호가 설정된 경우(클라우드)에만 로그인 화면을 보여 준다.
 * 내 PC 전용 모드(비밀번호 없음)에서는 그대로 통과한다.
 * 앱은 로그인된 뒤에만 그려서, 로그인 전에 단어·설정 API를 부르지 않는다.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>("checking");
  const [required, setRequired] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const check = useCallback(() => {
    setState("checking");
    api.authStatus()
      .then((s) => { setRequired(s.auth_required); setState(s.authenticated ? "open" : "login"); })
      .catch((e) => { setError(e instanceof ApiError ? e.message : "서버 상태를 확인하지 못했습니다."); setState("error"); });
  }, []);
  useEffect(check, [check]);

  // 사용 중에 세션이 끝나면(401) 로그인 화면으로
  useEffect(() => {
    const onUnauthorized = () => setState("login");
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  const logout = useCallback(async () => {
    try { await api.logout(); } finally { setState("login"); }
  }, []);

  if (state === "checking") return <div className="min-h-dvh grid place-items-center"><Spinner label="연결하는 중…" /></div>;
  if (state === "error") return <div className="min-h-dvh grid place-items-center p-6 max-w-[480px] mx-auto"><ErrorBox message={error ?? ""} onRetry={check} /></div>;
  if (state === "login") return <LoginPage onDone={() => setState("open")} />;
  return <Ctx.Provider value={{ authRequired: required, logout }}>{children}</Ctx.Provider>;
}

function LoginPage({ onDone }: { onDone: () => void }) {
  const [pw, setPw] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!pw) return;
    setBusy(true); setErr(null);
    try {
      await api.login(pw);
      setPw("");
      onDone();
    } catch (e2) {
      setErr(e2 instanceof ApiError ? e2.message : "로그인하지 못했습니다.");
    } finally { setBusy(false); }
  };

  return (
    <main className="min-h-dvh flex items-center justify-center p-5 max-w-[480px] mx-auto">
      <Card className="w-full p-6 space-y-5">
        <div className="text-center space-y-2">
          <span className="mx-auto size-12 rounded-2xl bg-leaf-50 text-leaf-600 flex items-center justify-center"><LockKeyhole className="size-6" aria-hidden /></span>
          <h1 className="text-xl font-bold">코토바 노트 <span className="jp text-leaf-500 whitespace-nowrap">言葉ノート</span></h1>
          <p className="text-sm text-muted">내 단어장을 열려면 비밀번호를 입력하세요.</p>
        </div>
        <form onSubmit={submit} className="space-y-3">
          <label className="block">
            <span className="sr-only">비밀번호</span>
            <span className="relative block">
              <input type={show ? "text" : "password"} value={pw} onChange={(e) => setPw(e.target.value)} autoFocus
                autoComplete="current-password" placeholder="비밀번호" className={`${inputCls} pr-11`} maxLength={200} />
              <button type="button" onClick={() => setShow((v) => !v)} aria-label={show ? "비밀번호 숨기기" : "비밀번호 보기"}
                className="absolute right-1 top-1/2 -translate-y-1/2 size-9 inline-flex items-center justify-center text-muted rounded-full hover:bg-leaf-50">
                {show ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
              </button>
            </span>
          </label>
          {err && <p role="alert" className="text-sm text-berry">{err}</p>}
          <Button type="submit" className="w-full" loading={busy} disabled={!pw}>로그인</Button>
        </form>
        <p className="text-xs text-muted text-center leading-relaxed">한 번 로그인하면 이 기기에서 30일 동안 유지됩니다.<br />공용 기기에서는 사용 후 더보기 → 로그아웃을 눌러 주세요.</p>
      </Card>
    </main>
  );
}
