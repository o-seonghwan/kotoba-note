import { createContext, useCallback, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Eye, EyeOff, LockKeyhole } from "lucide-react";
import { ApiError, UNAUTHORIZED_EVENT, api, type AccountInfo, type AuthStatus } from "../api/client";
import { Button, Card, ErrorBox, Spinner, inputCls } from "../components/ui";

interface AuthCtx {
  authRequired: boolean;
  mode: AuthStatus["auth_mode"];
  user: AccountInfo | null;
  isAdmin: boolean;
  logout: () => Promise<void>;
  /** 내 계정 정보(이름·Key 등록 여부)를 다시 불러온다 */
  refreshUser: () => Promise<void>;
  /** 서버에서 이미 로그아웃된 뒤(전체 로그아웃·탈퇴) 로그인 화면으로 */
  signedOut: () => void;
}
const Ctx = createContext<AuthCtx>({
  authRequired: false, mode: "none", user: null, isAdmin: true,
  logout: async () => undefined, refreshUser: async () => undefined, signedOut: () => undefined,
});
export const useAuth = () => useContext(Ctx);

type State = "checking" | "open" | "login" | "error";

/**
 * 로그인 관문 — 서버 설정에 따라 구글 로그인(여러 사용자) / 비밀번호(관리자 1명) / 로그인 없음(내 PC).
 * 앱은 로그인된 뒤에만 그려서, 로그인 전에 단어·설정 API를 부르지 않는다.
 * 사용자가 바뀌면 key 로 앱 전체를 새로 그려 이전 사용자의 화면 상태가 남지 않게 한다.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>("checking");
  const [status, setStatus] = useState<AuthStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  const check = useCallback(() => {
    setState("checking");
    api.authStatus()
      .then((s) => { setStatus(s); setState(s.authenticated ? "open" : "login"); })
      .catch((e) => { setError(e instanceof ApiError ? e.message : "서버 상태를 확인하지 못했습니다."); setState("error"); });
  }, []);
  useEffect(check, [check]);

  // 사용 중에 세션이 끝나면(401) 로그인 화면으로
  useEffect(() => {
    const onUnauthorized = () => setState("login");
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  const signedOut = useCallback(() => {
    setStatus((s) => (s ? { ...s, authenticated: false, user: null } : s));
    setState("login");
  }, []);
  const logout = useCallback(async () => {
    try { await api.logout(); } finally { signedOut(); }
  }, [signedOut]);
  const refreshUser = useCallback(async () => {
    setStatus(await api.authStatus());
  }, []);

  if (state === "checking") return <div className="min-h-dvh grid place-items-center"><Spinner label="연결하는 중…" /></div>;
  if (state === "error" || !status) return <div className="min-h-dvh grid place-items-center p-6 max-w-[480px] mx-auto"><ErrorBox message={error ?? ""} onRetry={check} /></div>;
  if (state === "login") return <LoginPage status={status} onDone={check} />;
  const user = status.user;
  return (
    <Ctx.Provider value={{ authRequired: status.auth_required, mode: status.auth_mode, user, isAdmin: !!user?.is_admin,
      logout, refreshUser, signedOut }}>
      <div key={user?.id ?? 0} className="contents">{children}</div>
    </Ctx.Provider>
  );
}

function LoginShell({ children, subtitle }: { children: ReactNode; subtitle: string }) {
  return (
    <main className="min-h-dvh flex items-center justify-center p-5 max-w-[480px] mx-auto">
      <Card className="w-full p-6 space-y-5">
        <div className="text-center space-y-2">
          <span className="mx-auto size-12 rounded-2xl bg-leaf-50 text-leaf-600 flex items-center justify-center"><LockKeyhole className="size-6" aria-hidden /></span>
          <h1 className="text-xl font-bold">코토바 노트 <span className="jp text-leaf-500 whitespace-nowrap">言葉ノート</span></h1>
          <p className="text-sm text-muted">{subtitle}</p>
        </div>
        {children}
      </Card>
    </main>
  );
}

const KEEP_NOTE = (
  <p className="text-xs text-muted text-center leading-relaxed">한 번 로그인하면 이 기기에서 30일 동안 유지됩니다.<br />공용 기기에서는 사용 후 더보기 → 로그아웃을 눌러 주세요.</p>
);

function LoginPage({ status, onDone }: { status: AuthStatus; onDone: () => void }) {
  if (status.auth_mode === "google" && status.google_client_id) return <GoogleLogin clientId={status.google_client_id} onDone={onDone} />;
  return <PasswordLogin onDone={onDone} />;
}

// ───────────── 구글 로그인 ─────────────

interface GsiApi {
  initialize: (cfg: { client_id: string; callback: (r: { credential: string }) => void }) => void;
  renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void;
}
declare global { interface Window { google?: { accounts: { id: GsiApi } } } }

let gsiPromise: Promise<GsiApi> | null = null;
function loadGsi(): Promise<GsiApi> {
  if (window.google?.accounts?.id) return Promise.resolve(window.google.accounts.id);
  gsiPromise ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://accounts.google.com/gsi/client";
    s.async = true;
    s.onload = () => (window.google?.accounts?.id ? resolve(window.google.accounts.id) : reject(new Error("gsi")));
    s.onerror = () => { gsiPromise = null; s.remove(); reject(new Error("gsi")); };
    document.head.appendChild(s);
  });
  return gsiPromise;
}

function GoogleLogin({ clientId, onDone }: { clientId: string; onDone: () => void }) {
  const btnRef = useRef<HTMLDivElement>(null);
  const [loadErr, setLoadErr] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  // 처음 온 사람: 구글 확인은 끝났고 초대 코드만 필요한 상태
  const [pending, setPending] = useState<string | null>(null);
  const [code, setCode] = useState("");

  const send = useCallback(async (credential: string, invite?: string) => {
    setBusy(true); setErr(null);
    try {
      await api.googleLogin(credential, invite);
      onDone();
    } catch (e) {
      if (e instanceof ApiError && (e.code === "invite_required" || e.code === "invite_invalid")) {
        setPending(credential);
        if (e.code === "invite_invalid") setErr(e.message);
      } else {
        setPending(null);
        setErr(e instanceof ApiError ? e.message : "로그인하지 못했습니다.");
      }
    } finally { setBusy(false); }
  }, [onDone]);

  useEffect(() => {
    if (pending) return;
    let alive = true;
    loadGsi().then((gsi) => {
      if (!alive || !btnRef.current) return;
      gsi.initialize({ client_id: clientId, callback: (r) => void send(r.credential) });
      gsi.renderButton(btnRef.current, { theme: "outline", size: "large", shape: "pill", text: "continue_with", locale: "ko", width: 280 });
    }).catch(() => { if (alive) setLoadErr(true); });
    return () => { alive = false; };
  }, [clientId, send, pending]);

  if (pending) {
    const submit = (e: FormEvent) => { e.preventDefault(); if (code.trim()) void send(pending, code.trim()); };
    return (
      <LoginShell subtitle="처음 오셨네요! 관리자에게 받은 초대 코드를 입력하면 가입이 끝납니다.">
        <form onSubmit={submit} className="space-y-3">
          <label className="block">
            <span className="text-sm font-medium">초대 코드</span>
            <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} autoFocus autoComplete="off" spellCheck={false}
              placeholder="ABCD-EFGH-JKLM" className={`${inputCls} mt-1 tracking-widest font-mono`} maxLength={40} />
          </label>
          {err && <p role="alert" className="text-sm text-berry">{err}</p>}
          <Button type="submit" className="w-full" loading={busy} disabled={!code.trim()}>가입하고 시작하기</Button>
          <Button type="button" variant="ghost" className="w-full" onClick={() => { setPending(null); setErr(null); setCode(""); }}>다른 구글 계정으로</Button>
        </form>
        <p className="text-xs text-muted text-center leading-relaxed">가입하면 구글 계정의 이름·이메일이 이 앱 서버에 저장됩니다(로그인 확인용).<br />단어장과 학습 기록은 나만 볼 수 있습니다.</p>
      </LoginShell>
    );
  }

  return (
    <LoginShell subtitle="구글 계정으로 로그인하세요. 처음이면 초대 코드가 필요합니다.">
      <div className="flex flex-col items-center gap-3 min-h-11">
        {loadErr
          ? <ErrorBox message="구글 로그인 버튼을 불러오지 못했습니다. 인터넷 연결을 확인하거나, 광고·추적 차단 기능을 잠시 꺼 주세요." onRetry={() => location.reload()} />
          : <div ref={btnRef} />}
        {busy && <Spinner label="로그인하는 중…" />}
        {err && <p role="alert" className="text-sm text-berry text-center">{err}</p>}
      </div>
      {KEEP_NOTE}
    </LoginShell>
  );
}

// ───────────── 비밀번호 로그인(관리자 1명 방식) ─────────────

function PasswordLogin({ onDone }: { onDone: () => void }) {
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
    <LoginShell subtitle="내 단어장을 열려면 비밀번호를 입력하세요.">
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
      {KEEP_NOTE}
    </LoginShell>
  );
}
