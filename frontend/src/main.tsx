import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import "./index.css";
import { AppShell } from "./components/AppShell";
import { AppProvider } from "./lib/AppContext";
import { AuthGate } from "./lib/auth";
import HomePage from "./pages/HomePage";
import WordsPage from "./pages/WordsPage";
import WordDetailPage from "./pages/WordDetailPage";
import WordFormPage from "./pages/WordFormPage";
import CollectPage from "./pages/CollectPage";
import SettingsPage from "./pages/SettingsPage";
import ScanPage from "./pages/ScanPage";
import SongsPage from "./pages/SongsPage";
import SongDetailPage from "./pages/SongDetailPage";
import StudyPage from "./pages/StudyPage";
import FlashcardPage from "./pages/FlashcardPage";
import QuizPage from "./pages/QuizPage";
import MistakesPage from "./pages/MistakesPage";
import ConjugationPage from "./pages/ConjugationPage";
import ExamPage from "./pages/ExamPage";
import ReadingPage from "./pages/ReadingPage";
import ReadingViewPage from "./pages/ReadingViewPage";
import ComparePage from "./pages/ComparePage";
import DataPage from "./pages/DataPage";
import MorePage from "./pages/MorePage";
import { EmptyState, Spinner } from "./components/ui";

// 차트 라이브러리(Recharts)를 쓰는 화면은 필요할 때만 불러와 첫 화면을 가볍게 한다
const SongAnalyzePage = lazy(() => import("./pages/SongAnalyzePage"));
const ReviewPage = lazy(() => import("./pages/ReviewPage"));
const StatsPage = lazy(() => import("./pages/StatsPage"));
const AccountPage = lazy(() => import("./pages/AccountPage"));
const AdminPage = lazy(() => import("./pages/AdminPage"));
const lazyEl = (el: React.ReactNode) => <Suspense fallback={<Spinner />}>{el}</Suspense>;
import { Compass } from "lucide-react";
import { Link } from "react-router-dom";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthGate>
    <AppProvider>
      <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/+$/, "") || undefined}>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<HomePage />} />
            <Route path="words" element={<WordsPage />} />
            <Route path="words/new" element={<WordFormPage />} />
            <Route path="words/:id" element={<WordDetailPage />} />
            <Route path="words/:id/edit" element={<WordFormPage />} />
            <Route path="collect" element={<CollectPage />} />
            <Route path="scan" element={<ScanPage />} />
            <Route path="songs" element={<SongsPage />} />
            <Route path="songs/:id" element={<SongDetailPage />} />
            <Route path="songs/:id/analyze" element={lazyEl(<SongAnalyzePage />)} />
            <Route path="study" element={<StudyPage />} />
            <Route path="study/flashcards" element={<FlashcardPage />} />
            <Route path="study/quiz" element={<QuizPage />} />
            <Route path="review" element={lazyEl(<ReviewPage />)} />
            <Route path="mistakes" element={<MistakesPage />} />
            <Route path="conjugation" element={<ConjugationPage />} />
            <Route path="exam" element={<ExamPage />} />
            <Route path="reading" element={<ReadingPage />} />
            <Route path="reading/:id" element={<ReadingViewPage />} />
            <Route path="compare" element={<ComparePage />} />
            <Route path="stats" element={lazyEl(<StatsPage />)} />
            <Route path="data" element={<DataPage />} />
            <Route path="more" element={<MorePage />} />
            <Route path="account" element={lazyEl(<AccountPage />)} />
            <Route path="admin" element={lazyEl(<AdminPage />)} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<EmptyState icon={<Compass className="size-6" />} title="페이지를 찾을 수 없습니다"
              action={<Link to="/" className="text-leaf-600 underline">홈으로</Link>} />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AppProvider>
    </AuthGate>
  </StrictMode>,
);
