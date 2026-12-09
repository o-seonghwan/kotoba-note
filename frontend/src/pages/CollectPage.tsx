import { Link } from "react-router-dom";
import { Camera, ChevronRight, Music, PenLine } from "lucide-react";
import { TopBar } from "../components/AppShell";
import { Card } from "../components/ui";

/** 단어 수집 허브. 구현된 수집 경로만 노출한다. */
const ITEMS = [
  { to: "/scan", Icon: Camera, title: "AI 사진 스캔", desc: "단어장 사진을 찍거나 올리면 AI가 단어를 뽑아 줘요. 저장 전에 직접 검토합니다." },
  { to: "/songs", Icon: Music, title: "노래로 단어 모으기", desc: "노래를 검색하고 가지고 있는 가사를 넣으면 가사 속 단어를 분석해 노래별 단어장을 만들어요." },
  { to: "/words/new", Icon: PenLine, title: "직접 추가", desc: "일본어 표기만 입력해도 저장돼요. 뜻·읽기·예문은 선택 입력." },
];

export default function CollectPage() {
  return (
    <div>
      <TopBar title="단어 수집" />
      <ul className="p-4 space-y-2">
        {ITEMS.map(({ to, Icon, title, desc }) => (
          <li key={to}>
            <Link to={to}>
              <Card className="p-4 flex items-center gap-3 hover:bg-leaf-50">
                <div className="size-11 rounded-xl bg-leaf-50 text-leaf-600 flex items-center justify-center"><Icon className="size-5" /></div>
                <div className="flex-1"><p className="font-bold">{title}</p><p className="text-sm text-muted">{desc}</p></div>
                <ChevronRight className="size-5 text-muted" />
              </Card>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
