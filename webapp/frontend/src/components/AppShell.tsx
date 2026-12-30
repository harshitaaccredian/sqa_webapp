import React, { useState } from "react";
import {
  Activity,
  FileCheck2,
  FolderArchive,
  LineChart,
  LogOut,
  Menu,
  Moon,
  PlusCircle,
  Settings,
  ShieldCheck,
  Sun,
  Users,
  X,
} from "lucide-react";
import type { AuthUser, NavPage } from "../types";

interface AppShellProps {
  activePage: NavPage;
  onNavigate: (page: NavPage) => void;
  user: AuthUser;
  onSignOut: () => void;
  reviewerId: string;
  onReviewerIdChange: (value: string) => void;
  darkMode: boolean;
  onToggleTheme: () => void;
  pendingCount: number;
  headerAction?: React.ReactNode;
  children: React.ReactNode;
}

const NAV_ITEMS: {
  id: NavPage;
  label: string;
  section: "Workspace" | "Insights" | "Admin";
  adminOnly?: boolean;
  icon: React.ComponentType<{ className?: string }>;
}[] = [
  { id: "pipeline", label: "Sales QA Application", section: "Workspace", icon: PlusCircle },
  { id: "review", label: "Review Report", section: "Workspace", icon: FileCheck2 },
  { id: "logs", label: "Report Logs", section: "Workspace", icon: FolderArchive },
  { id: "rep-analysis", label: "Sales Rep Analysis", section: "Insights", adminOnly: true, icon: Users },
  { id: "executive", label: "Executive Dashboard", section: "Insights", adminOnly: true, icon: LineChart },
  { id: "activity", label: "User Activity", section: "Admin", adminOnly: true, icon: Activity },
  { id: "settings", label: "Sales Rep Directory", section: "Admin", adminOnly: true, icon: Settings },
];

export const PAGE_TITLES: Record<NavPage, string> = {
  pipeline: "Sales QA Application",
  review: "Review Report",
  logs: "Report Logs",
  "rep-analysis": "Sales Rep Analysis",
  executive: "Executive Dashboard",
  activity: "User Activity",
  settings: "Sales Rep Directory",
};

export const AppShell: React.FC<AppShellProps> = ({
  activePage,
  onNavigate,
  user,
  onSignOut,
  reviewerId,
  onReviewerIdChange,
  darkMode,
  onToggleTheme,
  pendingCount,
  headerAction,
  children,
}) => {
  const [mobileOpen, setMobileOpen] = useState(false);

  const initials = (user.name || user.email || "AD")
    .trim()
    .split(/\s+/)
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const renderSidebarContent = () => (
    <div className="flex h-full flex-col justify-between">
      <div>
        <div className="flex h-16 items-center justify-between border-b border-slate-200 px-5 dark:border-slate-800">
          <button
            onClick={() => {
              onNavigate("pipeline");
              setMobileOpen(false);
            }}
            className="flex items-center gap-2.5 text-left"
          >
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-white shadow-sm">
              <ShieldCheck className="h-4.5 w-4.5" />
            </div>
            <div>
              <div className="font-display text-base font-bold leading-tight tracking-tight text-slate-900 dark:text-white">
                Accredian QA
              </div>
              <div className="text-[11px] font-medium text-blue-600 dark:text-blue-400">
                Sales Call Intelligence
              </div>
            </div>
          </button>
          <button
            onClick={() => setMobileOpen(false)}
            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden dark:hover:bg-slate-800"
            aria-label="Close navigation"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="mt-5 space-y-6 px-3" aria-label="Primary navigation">
          {(user.role === "admin"
            ? (["Workspace", "Insights", "Admin"] as const)
            : (["Workspace"] as const)
          ).map((section) => {
            const sectionItems = NAV_ITEMS.filter(
              (item) => item.section === section && (!item.adminOnly || user.role === "admin")
            );
            if (sectionItems.length === 0) return null;
            return (
              <div key={section}>
                <div className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                  {section}
                </div>
                <div className="space-y-0.5">
                  {sectionItems.map((item) => {
                    const Icon = item.icon;
                    const active = activePage === item.id;
                    return (
                      <button
                        key={item.id}
                        onClick={() => {
                          onNavigate(item.id);
                          setMobileOpen(false);
                        }}
                        className={`flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-left text-sm font-medium transition-colors whitespace-nowrap ${
                          active
                            ? "bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-400"
                            : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-slate-100"
                        }`}
                      >
                        <span className="flex items-center gap-2.5">
                          <Icon className={`h-4 w-4 shrink-0 ${active ? "text-blue-600 dark:text-blue-400" : ""}`} />
                          <span>{item.label}</span>
                        </span>
                        {item.id === "review" && pendingCount > 0 && (
                          <span className="rounded-full bg-amber-100 px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
                            {pendingCount}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>
      </div>

      <div className="space-y-3 border-t border-slate-200 p-4 dark:border-slate-800">
        <div className="flex items-center gap-2.5 px-1">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-blue-600 text-xs font-bold text-white">
            {initials}
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-semibold text-slate-900 dark:text-white">
              {user.name}
            </div>
            <div className="truncate text-[11px] text-slate-500 dark:text-slate-400">
              {user.email}
            </div>
          </div>
        </div>

        <div>
          <label
            htmlFor="sidebar-reviewer-id"
            className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500"
          >
            Auditor Name / ID
          </label>
          <input
            id="sidebar-reviewer-id"
            type="text"
            value={reviewerId}
            onChange={(e) => onReviewerIdChange(e.target.value)}
            placeholder="Enter auditor name…"
            className="w-full min-w-0 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          />
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={onToggleTheme}
            className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 whitespace-nowrap dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white"
            aria-label="Toggle color theme"
          >
            {darkMode ? (
              <>
                <Sun className="h-3.5 w-3.5" />
                Light
              </>
            ) : (
              <>
                <Moon className="h-3.5 w-3.5" />
                Dark
              </>
            )}
          </button>
          <button
            onClick={onSignOut}
            className="flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:border-red-200 hover:bg-red-50 hover:text-red-700 whitespace-nowrap dark:border-slate-700 dark:text-slate-300 dark:hover:border-red-900 dark:hover:bg-red-950/40 dark:hover:text-red-400"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900 dark:bg-[#0B0F17] dark:text-slate-100">
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white lg:fixed lg:inset-y-0 lg:left-0 lg:block dark:border-slate-800 dark:bg-[#101622]">
        {renderSidebarContent()}
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div
            className="absolute inset-0 bg-slate-950/50 backdrop-blur-[1px]"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative h-full w-64 border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-[#101622]">
            {renderSidebarContent()}
          </aside>
        </div>
      )}

      {/* Main viewport */}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b border-slate-200 bg-white/90 px-4 backdrop-blur-sm sm:px-6 lg:px-8 dark:border-slate-800 dark:bg-[#101622]/90">
          <div className="flex min-w-0 items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden dark:text-slate-300 dark:hover:bg-slate-800"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex min-w-0 items-center gap-2 text-sm">
              <span className="hidden text-slate-400 sm:inline dark:text-slate-500">
                Accredian QA
              </span>
              <span className="hidden text-slate-300 sm:inline dark:text-slate-700">/</span>
              <span className="truncate font-display font-semibold text-slate-900 dark:text-white">
                {PAGE_TITLES[activePage]}
              </span>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-3">{headerAction}</div>
        </header>

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <div className="mx-auto max-w-[1320px]">{children}</div>
        </main>
      </div>
    </div>
  );
};
