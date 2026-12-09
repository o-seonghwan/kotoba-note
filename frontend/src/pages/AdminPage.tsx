import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Copy, Ticket, Trash2, Users } from "lucide-react";
import { ApiError, api, type AdminUser, type InviteItem } from "../api/client";
import { TopBar } from "../components/AppShell";
import { Button, Card, ConfirmDialog, ErrorBox, Field, IconButton, inputCls } from "../components/ui";
import { useApp } from "../lib/AppContext";
import { useAuth } from "../lib/auth";
import { TypedConfirm } from "./DataPage";

const STATE_KO: Record<InviteItem["state"], string> = { active: "사용 가능", used_up: "모두 사용됨", expired: "만료", revoked: "취소됨" };
const day = (s: string | null) => (s ? new Date(s.endsWith("Z") ? s : s + "Z").toLocaleDateString("ko-KR") : "-");

/** 회원 관리(관리자 전용) — 초대 코드 만들기·취소, 사용자 목록·사용 중지·삭제 */
export default function AdminPage() {
  const { isAdmin } = useAuth();
  const { toast } = useApp();
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [invites, setInvites] = useState<InviteItem[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [uses, setUses] = useState(1);
  const [days, setDays] = useState(14);
  const [created, setCreated] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [revoke, setRevoke] = useState<InviteItem | null>(null);
  const [toggle, setToggle] = useState<AdminUser | null>(null);
  const [remove, setRemove] = useState<AdminUser | null>(null);

  const load = useCallback(() => {
    setErr(null);
    Promise.all([api.adminUsers(), api.invites()])
      .then(([u, i]) => { setUsers(u.items); setInvites(i.items); })
      .catch((e) => setErr(e instanceof ApiError ? e.message : "목록을 불러오지 못했습니다."));
  }, []);
  useEffect(() => { if (isAdmin) load(); }, [isAdmin, load]);

  const fail = (e: unknown, fallback: string) => toast(e instanceof ApiError ? e.message : fallback, "error");

  const create = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await api.createInvite({ note: note.trim() || undefined, max_uses: uses, days });
      setCreated(r.code ?? null);
      setNote("");
      load();
    } catch (e2) { fail(e2, "초대 코드를 만들지 못했습니다."); } finally { setBusy(false); }
  };

  const copy = async (code: string) => {
    try { await navigator.clipboard.writeText(code); toast("초대 코드를 복사했습니다."); }
    catch { toast("복사하지 못했습니다. 코드를 길게 눌러 직접 복사해 주세요.", "error"); }
  };

  if (!isAdmin) return <div><TopBar title="회원 관리" back="/more" /><p className="p-4 text-sm text-muted">관리자만 볼 수 있는 화면입니다.</p></div>;

  return (
    <div>
      <TopBar title="회원 관리" back="/more" />
      <div className="p-4 space-y-4">
        {err && <ErrorBox message={err} onRetry={load} />}

        <Card className="p-4 space-y-3">
          <h2 className="font-bold flex items-center gap-1.5"><Ticket className="size-4 text-leaf-600" aria-hidden />초대 코드 만들기</h2>
          <p className="text-xs text-muted">초대 코드를 받은 사람만 구글 계정으로 가입할 수 있습니다. 코드는 만든 직후 한 번만 보여 줍니다.</p>
          <form onSubmit={create} className="space-y-3">
            <Field label="메모 (누구에게 줄지)">
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="예: 동생" className={inputCls} maxLength={100} />
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="사용 가능 인원">
                <select value={uses} onChange={(e) => setUses(Number(e.target.value))} className={inputCls}>
                  {[1, 3, 5, 10].map((n) => <option key={n} value={n}>{n}명</option>)}
                </select>
              </Field>
              <Field label="유효 기간">
                <select value={days} onChange={(e) => setDays(Number(e.target.value))} className={inputCls}>
                  {[1, 7, 14, 30].map((n) => <option key={n} value={n}>{n}일</option>)}
                </select>
              </Field>
            </div>
            <Button type="submit" className="w-full" loading={busy}>초대 코드 만들기</Button>
          </form>
          {created && (
            <div className="rounded-xl bg-leaf-50 p-3 space-y-2" role="status">
              <p className="text-xs text-muted">새 초대 코드 — 지금 복사해 전달하세요(다시 볼 수 없습니다).</p>
              <div className="flex items-center gap-2">
                <span className="flex-1 font-mono text-lg tracking-widest select-all break-all">{created}</span>
                <IconButton label="초대 코드 복사" onClick={() => void copy(created)}><Copy className="size-5" /></IconButton>
              </div>
            </div>
          )}
          {invites && invites.length > 0 && (
            <ul className="divide-y divide-line/60 text-sm">
              {invites.map((i) => (
                <li key={i.id} className="py-2 flex items-center gap-2">
                  <span className="flex-1 min-w-0">
                    <span className="font-mono">…{i.hint}</span> {i.note && <span className="text-muted">· {i.note}</span>}
                    <span className="block text-xs text-muted">{STATE_KO[i.state]} · {i.used_count}/{i.max_uses}명 · ~{day(i.expires_at)}</span>
                  </span>
                  {i.state === "active" && (
                    <IconButton label={`초대 코드 …${i.hint} 취소`} onClick={() => setRevoke(i)}><Trash2 className="size-4 text-berry" /></IconButton>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="p-4 space-y-3">
          <h2 className="font-bold flex items-center gap-1.5"><Users className="size-4 text-leaf-600" aria-hidden />사용자 {users && <span className="text-sm font-normal text-muted">{users.length}명</span>}</h2>
          {!users ? <p className="text-sm text-muted">불러오는 중…</p> : (
            <ul className="divide-y divide-line/60 text-sm">
              {users.map((u) => (
                <li key={u.id} className="py-2.5 space-y-1.5">
                  <div className="flex items-start gap-2">
                    <span className="flex-1 min-w-0">
                      <span className="font-medium">{u.name || "이름 없음"}</span>
                      {u.is_admin && <span className="ml-1 text-xs text-leaf-600">관리자</span>}
                      {!u.is_active && <span className="ml-1 text-xs text-berry">사용 중지</span>}
                      <span className="block text-xs text-muted break-all">{u.email || "-"}</span>
                      <span className="block text-xs text-muted">단어 {u.word_count}개 · 가입 {day(u.created_at)} · 최근 로그인 {day(u.last_login_at)}{u.has_gemini_key ? " · Key 등록" : ""}</span>
                    </span>
                  </div>
                  {!u.is_admin && (
                    <div className="flex gap-2">
                      <Button variant="secondary" className="h-9 text-sm flex-1" onClick={() => setToggle(u)}>{u.is_active ? "사용 중지" : "다시 허용"}</Button>
                      <Button variant="secondary" className="h-9 text-sm text-berry" onClick={() => setRemove(u)}>삭제</Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <ConfirmDialog open={!!revoke} title="초대 코드를 취소할까요?" message="아직 이 코드로 가입하지 않은 사람은 더 이상 가입할 수 없습니다. 이미 가입한 사람은 그대로입니다."
        confirmLabel="취소하기" danger onCancel={() => setRevoke(null)}
        onConfirm={async () => { try { if (revoke) await api.revokeInvite(revoke.id); setRevoke(null); load(); } catch (e) { fail(e, "취소하지 못했습니다."); } }} />
      <ConfirmDialog open={!!toggle} title={toggle?.is_active ? "이 사용자를 사용 중지할까요?" : "다시 사용할 수 있게 할까요?"}
        message={toggle?.is_active ? "바로 로그아웃되고 다시 로그인할 수 없습니다. 데이터는 지워지지 않습니다." : "다시 로그인해 쓸 수 있게 됩니다."}
        confirmLabel={toggle?.is_active ? "사용 중지" : "허용"} danger={!!toggle?.is_active} onCancel={() => setToggle(null)}
        onConfirm={async () => { try { if (toggle) await api.adminSetActive(toggle.id, !toggle.is_active); setToggle(null); load(); } catch (e) { fail(e, "바꾸지 못했습니다."); } }} />
      <TypedConfirm open={!!remove} busy={busy} phrase="사용자 삭제" title={`${remove?.name || "이 사용자"}를 삭제할까요?`}
        message={<>이 사용자의 계정과 <b>모든 데이터(단어 {remove?.word_count ?? 0}개 포함)</b>가 바로 삭제되며 되돌릴 수 없습니다. 필요하면 먼저 전체 백업을 만드세요.</>}
        onCancel={() => setRemove(null)}
        onConfirm={async (p) => { setBusy(true); try { if (remove) await api.adminDeleteUser(remove.id, p); toast("사용자를 삭제했습니다."); setRemove(null); load(); } catch (e) { fail(e, "삭제하지 못했습니다."); } finally { setBusy(false); } }} />
    </div>
  );
}
