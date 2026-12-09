import { useState, type FormEvent } from "react";
import { ExternalLink, KeyRound, LogOut, ShieldCheck, UserX } from "lucide-react";
import { ApiError, api } from "../api/client";
import { TopBar } from "../components/AppShell";
import { Button, Card, ConfirmDialog, inputCls } from "../components/ui";
import { useApp } from "../lib/AppContext";
import { useAuth } from "../lib/auth";
import { TypedConfirm } from "./DataPage";

/** 내 계정 — 내 Gemini API Key 등록, 모든 기기 로그아웃, 회원 탈퇴 */
export default function AccountPage() {
  const { user, isAdmin, mode, refreshUser, signedOut } = useAuth();
  const { toast, refreshAi } = useApp();
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [askRemove, setAskRemove] = useState(false);
  const [askAll, setAskAll] = useState(false);
  const [askDelete, setAskDelete] = useState(false);

  const fail = (e: unknown, fallback: string) => toast(e instanceof ApiError ? e.message : fallback, "error");

  const saveKey = async (e: FormEvent) => {
    e.preventDefault();
    if (!key.trim()) return;
    setBusy("key");
    try {
      await api.setGeminiKey(key.trim());
      setKey("");
      await refreshUser();
      refreshAi();
      toast("Gemini API Key를 저장했습니다. 이제 AI 기능을 쓸 수 있어요.");
    } catch (e2) { fail(e2, "Key를 저장하지 못했습니다."); } finally { setBusy(null); }
  };

  const removeKey = async () => {
    setBusy("remove");
    try { await api.deleteGeminiKey(); await refreshUser(); refreshAi(); toast("저장된 Key를 지웠습니다."); setAskRemove(false); }
    catch (e) { fail(e, "Key를 지우지 못했습니다."); } finally { setBusy(null); }
  };

  const logoutAll = async () => {
    setBusy("all");
    try { await api.logoutAll(); signedOut(); }
    catch (e) { fail(e, "로그아웃하지 못했습니다."); setBusy(null); }
  };

  const deleteAccount = async (phrase: string) => {
    setBusy("delete");
    try { await api.deleteAccount(phrase); signedOut(); }
    catch (e) { fail(e, "탈퇴하지 못했습니다."); setBusy(null); }
  };

  if (!user) return <div><TopBar title="내 계정" back="/more" /><p className="p-4 text-sm text-muted">계정 정보를 불러오지 못했습니다.</p></div>;

  return (
    <div>
      <TopBar title="내 계정" back="/more" />
      <div className="p-4 space-y-4">
        <Card className="p-4 space-y-1">
          <p className="font-bold">{user.name || "이름 없음"} {isAdmin && <span className="ml-1 text-xs font-medium text-leaf-600 bg-leaf-50 rounded-full px-2 py-0.5 align-middle">관리자</span>}</p>
          {user.email && <p className="text-sm text-muted break-all">{user.email}</p>}
          <p className="text-xs text-muted pt-1">내 단어장·학습 기록은 나만 볼 수 있습니다.</p>
        </Card>

        <Card className="p-4 space-y-3">
          <h2 className="font-bold flex items-center gap-1.5"><KeyRound className="size-4 text-leaf-600" aria-hidden />AI 기능용 Gemini API Key</h2>
          {user.has_gemini_key ? (
            <p className="text-sm">등록됨 · 끝자리 <span className="font-mono">…{user.gemini_key_hint}</span></p>
          ) : user.uses_server_key ? (
            <p className="text-sm">서버에 설정된 관리자 Key를 쓰는 중입니다. 본인 Key를 등록하면 그 Key를 먼저 씁니다.</p>
          ) : (
            <p className="text-sm">아직 없습니다. 사진 스캔·가사 분석·AI 독해 등 AI 기능을 쓰려면 본인 Key를 등록하세요. 단어장·학습은 Key 없이도 쓸 수 있습니다.</p>
          )}
          <form onSubmit={saveKey} className="space-y-2">
            <label className="block">
              <span className="sr-only">Gemini API Key</span>
              <input type="password" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" spellCheck={false}
                placeholder={user.has_gemini_key ? "새 Key로 바꾸려면 붙여 넣기" : "AIza로 시작하는 Key 붙여 넣기"} className={`${inputCls} font-mono`} maxLength={200} />
            </label>
            <div className="flex gap-2">
              <Button type="submit" className="flex-1" loading={busy === "key"} disabled={!key.trim()}>저장</Button>
              {user.has_gemini_key && <Button type="button" variant="secondary" className="text-berry" onClick={() => setAskRemove(true)}>지우기</Button>}
            </div>
          </form>
          <ul className="text-xs text-muted space-y-1 leading-relaxed list-disc pl-4">
            <li>Key는 <a className="text-leaf-600 underline inline-flex items-center gap-0.5" href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer noopener">Google AI Studio<ExternalLink className="size-3" aria-hidden /></a>에서 무료로 만들 수 있습니다. AI 사용량은 Key 주인(본인) 계정으로 집계됩니다.</li>
            <li>서버에 암호화해 보관하고, 화면에는 끝 4자리만 보여 줍니다(관리자 메뉴에서도 원문은 보이지 않습니다).</li>
            <li>AI 기능을 쓸 때 사진·가사 등의 내용이 Google Gemini로 전송됩니다.</li>
          </ul>
        </Card>

        {mode !== "none" && (
          <Card className="p-4 space-y-3">
            <h2 className="font-bold flex items-center gap-1.5"><ShieldCheck className="size-4 text-leaf-600" aria-hidden />보안</h2>
            <Button variant="secondary" className="w-full" onClick={() => setAskAll(true)}><LogOut className="size-4" aria-hidden />모든 기기에서 로그아웃</Button>
            <p className="text-xs text-muted">휴대폰을 잃어버렸거나 공용 기기에서 로그아웃을 잊었을 때 쓰세요.</p>
          </Card>
        )}

        {mode === "google" && !isAdmin && (
          <Card className="p-4 space-y-3 border-berry/30">
            <h2 className="font-bold flex items-center gap-1.5 text-berry"><UserX className="size-4" aria-hidden />회원 탈퇴</h2>
            <p className="text-xs text-muted">내 계정과 모든 데이터(단어·단어장·학습 기록·노래·설정·저장된 Key)를 지웁니다. 되돌릴 수 없으니 필요하면 먼저 데이터 관리에서 단어장을 내보내세요.</p>
            <Button variant="danger" className="w-full" onClick={() => setAskDelete(true)}>회원 탈퇴…</Button>
          </Card>
        )}
      </div>

      <ConfirmDialog open={askRemove} title="저장된 Key를 지울까요?" message="지우면 AI 기능을 쓸 수 없습니다(관리자는 서버 Key가 있으면 그것을 씁니다)."
        confirmLabel="지우기" danger loading={busy === "remove"} onCancel={() => setAskRemove(false)} onConfirm={removeKey} />
      <ConfirmDialog open={askAll} title="모든 기기에서 로그아웃할까요?" message="이 기기를 포함해 로그인된 모든 기기에서 로그아웃됩니다. 데이터는 그대로 남습니다."
        confirmLabel="로그아웃" loading={busy === "all"} onCancel={() => setAskAll(false)} onConfirm={logoutAll} />
      <TypedConfirm open={askDelete} busy={busy === "delete"} phrase="회원 탈퇴" title="정말 탈퇴할까요?"
        message={<>내 계정과 <b>모든 데이터가 바로 삭제</b>되며 되돌릴 수 없습니다.</>}
        onCancel={() => setAskDelete(false)} onConfirm={deleteAccount} />
    </div>
  );
}
