import { Link } from "react-router-dom";
import { useState } from "react";
import { BarChart3, BookOpenText, ChevronRight, CircleUserRound, Database, GitCompareArrows, ListX, LogOut, Music, Settings, Users } from "lucide-react";
import { TopBar } from "../components/AppShell";
import { Card, ConfirmDialog } from "../components/ui";
import { useAuth } from "../lib/auth";

const ITEMS = [
  { to: "/stats", Icon: BarChart3, title: "학습 통계", desc: "학습량·정답률·학습 달력·노래별 완료율" },
  { to: "/data", Icon: Database, title: "데이터 관리", desc: "가져오기·내보내기(CSV·JSON·Anki)·백업·복구·초기화" },
  { to: "/mistakes", Icon: ListX, title: "오답 노트", desc: "틀린 단어와 오답 유형" },
  { to: "/reading", Icon: BookOpenText, title: "AI 독해", desc: "내 단어로 만든 지문 읽기" },
  { to: "/compare", Icon: GitCompareArrows, title: "단어 비교", desc: "비슷한 단어의 차이" },
  { to: "/songs", Icon: Music, title: "음악 학습", desc: "노래별 단어장과 학습 현황" },
  { to: "/settings", Icon: Settings, title: "설정", desc: "학습 목표·화면·발음·암기 기준" },
];

/** 더보기 — 하단 탭에 없는 화면 모음 */
export default function MorePage() {
  const { authRequired, logout, user, isAdmin, mode } = useAuth();
  const items = [
    ...(authRequired ? [{ to: "/account", Icon: CircleUserRound, title: "내 계정",
      desc: `${user?.name || user?.email || "계정"} · AI Key ${user?.has_gemini_key ? "등록됨" : user?.uses_server_key ? "서버 Key 사용" : "미등록"}` }] : []),
    ...(isAdmin && mode === "google" ? [{ to: "/admin", Icon: Users, title: "회원 관리", desc: "초대 코드 만들기·사용자 목록(관리자)" }] : []),
    ...ITEMS,
  ];
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <div>
      <TopBar title="더보기" />
      <ul className="p-4 space-y-2">
        {items.map(({ to, Icon, title, desc }) => (
          <li key={to}>
            <Link to={to}>
              <Card className="p-3.5 flex items-center gap-3 hover:bg-leaf-50">
                <span className="size-10 rounded-xl bg-leaf-50 text-leaf-600 flex items-center justify-center shrink-0"><Icon className="size-5" aria-hidden /></span>
                <span className="flex-1 min-w-0"><span className="font-medium block">{title}</span><span className="text-xs text-muted block truncate">{desc}</span></span>
                <ChevronRight className="size-5 text-muted" aria-hidden />
              </Card>
            </Link>
          </li>
        ))}
        {authRequired && (
          <li>
            <button type="button" onClick={() => setAsk(true)} className="w-full text-left">
              <Card className="p-3.5 flex items-center gap-3 hover:bg-leaf-50">
                <span className="size-10 rounded-xl bg-leaf-50 text-muted flex items-center justify-center shrink-0"><LogOut className="size-5" aria-hidden /></span>
                <span className="flex-1 min-w-0"><span className="font-medium block">로그아웃</span><span className="text-xs text-muted block truncate">이 기기에서 로그인 해제(데이터는 그대로)</span></span>
              </Card>
            </button>
          </li>
        )}
      </ul>
      <ConfirmDialog open={ask} title="로그아웃할까요?" message={`다시 쓰려면 ${mode === "google" ? "구글 계정으로 다시 로그인" : "비밀번호를 입력"}해야 합니다. 단어장과 학습 기록은 그대로 남습니다.`}
        confirmLabel="로그아웃" loading={busy} onCancel={() => setAsk(false)}
        onConfirm={async () => { setBusy(true); try { await logout(); } finally { setBusy(false); setAsk(false); } }} />
    </div>
  );
}
