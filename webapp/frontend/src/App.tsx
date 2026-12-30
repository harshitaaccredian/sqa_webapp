import { useEffect, useState } from "react";
import { Loader2, PlusCircle } from "lucide-react";
import type { AuthUser, NavPage } from "./types";
import { api, getAuthToken, setAuthToken } from "./api/client";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { LoginScreen } from "./components/LoginScreen";
import { AppShell } from "./components/AppShell";
import { PipelinePage } from "./pages/PipelinePage";
import { ReviewReportPage } from "./pages/ReviewReportPage";
import { ReportLogsPage } from "./pages/ReportLogsPage";
import { SalesRepAnalysisPage } from "./pages/SalesRepAnalysisPage";
import { ExecutiveDashboardPage } from "./pages/ExecutiveDashboardPage";
import { UserActivityPage } from "./pages/UserActivityPage";
import { SettingsPage } from "./pages/SettingsPage";

function AccredianQaApp() {
  const [authReady, setAuthReady] = useState(false);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [activePage, setActivePage] = useState<NavPage>("pipeline");
  const [darkMode, setDarkMode] = useState<boolean>(() => {
    try {
      return localStorage.getItem("accredian-qa-theme") === "dark";
    } catch {
      return false;
    }
  });
  const [reviewerId, setReviewerId] = useState<string>(() => {
    try {
      return localStorage.getItem("accredian-qa-reviewer") || "";
    } catch {
      return "";
    }
  });

  const [pendingCount, setPendingCount] = useState(0);
  const [activePipelineId, setActivePipelineId] = useState<string | null>(null);
  const [completedPipelineId, setCompletedPipelineId] = useState<string | null>(null);
  const [reviewSelectedId, setReviewSelectedId] = useState<string | null>(null);
  const [analysisTargetRep, setAnalysisTargetRep] = useState<string | null>(null);

  // Restore session from stored bearer token on boot
  useEffect(() => {
    const token = getAuthToken();
    if (!token) {
      setAuthReady(true);
      return;
    }
    api
      .me()
      .then((res) => {
        setUser(res.user);
        setReviewerId((prev) => prev || res.user.name || "");
      })
      .catch(() => {
        setAuthToken(null);
        setUser(null);
      })
      .finally(() => setAuthReady(true));
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", darkMode);
    try {
      localStorage.setItem("accredian-qa-theme", darkMode ? "dark" : "light");
    } catch {
      // ignore
    }
  }, [darkMode]);

  useEffect(() => {
    try {
      localStorage.setItem("accredian-qa-reviewer", reviewerId);
    } catch {
      // ignore
    }
  }, [reviewerId]);

  const refreshPendingCount = () => {
    api
      .getReviewQueue(false)
      .then((res) => setPendingCount(res.pending.length))
      .catch(() => {});
  };

  useEffect(() => {
    if (user) {
      refreshPendingCount();
    }
  }, [user]);

  const handleLogin = async (email: string, password: string) => {
    setAuthLoading(true);
    setAuthError(null);
    try {
      const res = await api.login(email, password);
      setUser(res.user);
      if (!reviewerId) {
        setReviewerId(res.user.name || "");
      }
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Sign-in failed.");
    } finally {
      setAuthLoading(false);
    }
  };

  const handleSignOut = async () => {
    await api.logout();
    setUser(null);
    setActivePipelineId(null);
    setCompletedPipelineId(null);
    setReviewSelectedId(null);
    setActivePage("pipeline");
  };

  if (!authReady) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 dark:bg-[#0B0F17]">
        <div className="flex items-center gap-2.5 text-sm text-slate-600 dark:text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
          Loading Accredian QA…
        </div>
      </div>
    );
  }

  if (!user) {
    return <LoginScreen onLogin={handleLogin} loading={authLoading} error={authError} />;
  }

  const handleOpenReport = (pipelineId: string) => {
    setCompletedPipelineId(pipelineId);
    setActivePipelineId(null);
    setActivePage("pipeline");
  };

  const headerAction =
    activePage !== "pipeline" || completedPipelineId ? (
      <button
        type="button"
        onClick={() => {
          setCompletedPipelineId(null);
          setReviewSelectedId(null);
          setActivePage("pipeline");
        }}
        className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 whitespace-nowrap"
      >
        <PlusCircle className="h-3.5 w-3.5" />
        New QA Run
      </button>
    ) : undefined;

  const isAdmin = user.role === "admin";
  const safePage: NavPage =
    !isAdmin && (activePage === "rep-analysis" || activePage === "executive" || activePage === "activity" || activePage === "settings")
      ? "pipeline"
      : activePage;

  return (
    <AppShell
      activePage={safePage}
      onNavigate={setActivePage}
      user={user}
      onSignOut={handleSignOut}
      reviewerId={reviewerId}
      onReviewerIdChange={setReviewerId}
      darkMode={darkMode}
      onToggleTheme={() => setDarkMode((d) => !d)}
      pendingCount={pendingCount}
      headerAction={headerAction}
    >
      {safePage === "pipeline" && (
        <PipelinePage
          isAdmin={isAdmin}
          reviewerId={reviewerId}
          onReviewerIdChange={setReviewerId}
          activePipelineId={activePipelineId}
          onActivePipelineIdChange={setActivePipelineId}
          completedPipelineId={completedPipelineId}
          onCompletedPipelineIdChange={setCompletedPipelineId}
          onJobCompleted={refreshPendingCount}
        />
      )}

      {safePage === "review" && (
        <ReviewReportPage
          isAdmin={isAdmin}
          reviewerId={reviewerId}
          onReviewerIdChange={setReviewerId}
          selectedPipelineId={reviewSelectedId}
          onSelectPipelineId={setReviewSelectedId}
          onQueueCountChange={setPendingCount}
        />
      )}

      {safePage === "logs" && (
        <ReportLogsPage isAdmin={isAdmin} onOpenReport={handleOpenReport} />
      )}

      {isAdmin && safePage === "rep-analysis" && (
        <SalesRepAnalysisPage
          initialRepName={analysisTargetRep}
          reviewerId={reviewerId}
          onReviewerIdChange={setReviewerId}
          onOpenReport={handleOpenReport}
        />
      )}

      {isAdmin && safePage === "executive" && (
        <ExecutiveDashboardPage
          onAnalyzeRep={(repName) => {
            setAnalysisTargetRep(repName);
            setActivePage("rep-analysis");
          }}
        />
      )}

      {isAdmin && safePage === "activity" && <UserActivityPage />}

      {isAdmin && safePage === "settings" && <SettingsPage />}
    </AppShell>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <AccredianQaApp />
    </ErrorBoundary>
  );
}
