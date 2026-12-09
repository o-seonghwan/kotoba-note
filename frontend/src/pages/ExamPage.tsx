import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, ClipboardCheck } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { QuizSessionBrief } from "../api/types";
import { TopBar } from "../components/AppShell";
import { StudySetup } from "../components/StudySetup";
import { Card, ErrorBox } from "../components/ui";
import { formatDate } from "../lib/labels";
import { formatDuration } from "../lib/study";

/** 시험 모드 — 문제 수·제한 시간·유형·범위 설정, 지난 시험 기록. */
export default function ExamPage() {
  const [history, setHistory] = useState<QuizSessionBrief[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setError(null);
    api.quizSessions(false, "exam", 20).then(setHistory).catch((e) => setError(e instanceof ApiError ? e.message : "시험 기록을 불러오지 못했습니다."));
  };
  useEffect(load, []);

  return (
    <div>
      <TopBar title="시험 모드" back="/study" />
      <div className="p-4 space-y-6">
        <StudySetup exam preset={{ kind: "quiz", types: ["mc_meaning", "mc_word", "in_meaning"] }} />

        <section aria-label="시험 기록" className="space-y-2">
          <h2 className="font-bold">시험 기록</h2>
          {error ? <ErrorBox message={error} onRetry={load} /> : !history ? null : !history.length ? (
            <p className="text-sm text-muted">아직 본 시험이 없습니다.</p>
          ) : (
            <ul className="space-y-2">
              {history.map((h) => (
                <li key={h.id}>
                  <Link to={`/study/quiz?session=${h.id}`}>
                    <Card className="p-3 flex items-center gap-3 hover:bg-leaf-50">
                      <ClipboardCheck className="size-5 text-leaf-600 shrink-0" aria-hidden />
                      <div className="flex-1 min-w-0">
                        <p className="font-medium">
                          {h.finished_at ? `${h.correct ?? 0}/${h.total} 정답 · ${h.total ? Math.round(((h.correct ?? 0) / h.total) * 100) : 0}점` : `진행 중 · ${h.answered}/${h.total}문제 답함`}
                        </p>
                        <p className="text-xs text-muted">
                          {formatDate(h.started_at)}{h.time_limit_sec ? ` · 제한 ${Math.round(h.time_limit_sec / 60)}분` : " · 시간 제한 없음"}
                          {h.finished_at && h.duration_sec != null ? ` · ${formatDuration(h.duration_sec)}` : ""}
                        </p>
                      </div>
                      <span className="text-sm text-leaf-600">{h.finished_at ? "결과" : "계속"}</span>
                      <ChevronRight className="size-5 text-muted" aria-hidden />
                    </Card>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
