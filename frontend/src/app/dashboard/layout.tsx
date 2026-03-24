"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import Link from "next/link";
import { signOut } from "@/lib/auth";
import { projects as projectsApi, pendingIssues as pendingApi, me as meApi, metrics as metricsApi } from "@/lib/api";
import {
  AlertTriangle,
  BarChart3,
  Blocks,
  ClipboardCheck,
  FileText,
  LayoutDashboard,
  Lightbulb,
  Loader2,
  Microscope,
  Network,
  ScrollText,
  Settings,
  LogOut,
  ChevronDown,
  Plus,
} from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ProjectContext } from "@/lib/project-context";
import { DashboardAuthContext } from "@/lib/dashboard-auth-context";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";


const CACHE_KEY_PROJECTS = "cachedProjects";
const CACHE_KEY_SELECTED = "currentProjectId";

function readCachedProjects(): any[] {
  try {
    const raw = localStorage.getItem(CACHE_KEY_PROJECTS);
    if (raw) return JSON.parse(raw);
  } catch { /* ignore corrupt cache */ }
  return [];
}

function writeCachedProjects(list: any[]) {
  try {
    localStorage.setItem(CACHE_KEY_PROJECTS, JSON.stringify(list));
  } catch { /* quota exceeded, etc. */ }
}

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [projectList, setProjectList] = useState<any[]>([]);
  const [currentProject, setCurrentProject] = useState<any>(null);
  const [showProjectMenu, setShowProjectMenu] = useState(false);
  const [loading, setLoading] = useState(true);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const [ready, setReady] = useState(false);
  const [authChecked, setAuthChecked] = useState(false);
  const queryClient = useQueryClient();
  const isAuthenticated = authChecked;

  const [posthogClearError, setPosthogClearError] = useState("");
  const clearPostHogError = useMutation({
    mutationFn: () => projectsApi.clearPostHogError(currentProject?.id),
    onSuccess: () => {
      setPosthogClearError("");
      setCurrentProject((prev: any) => prev ? { ...prev, posthog_status: "ok", posthog_status_message: null } : prev);
      window.dispatchEvent(new Event("projects:changed"));
    },
    onError: (err: any) => {
      const detail = err?.detail;
      if (typeof detail === "object" && Array.isArray(detail?.missing_scopes)) {
        setPosthogClearError(`Still missing: ${detail.missing_scopes.join(", ")}`);
      } else {
        setPosthogClearError(err?.message || "Verification failed");
      }
      setTimeout(() => setPosthogClearError(""), 6000);
    },
  });

  useEffect(() => {
    const cached = readCachedProjects();
    const savedId = localStorage.getItem(CACHE_KEY_SELECTED);
    const found = cached.find((p: any) => p.id === savedId) ?? cached[0] ?? null;
    setProjectList(cached);
    setCurrentProject(found);
    setLoading(!found);
    // Never block interactions while network bootstrap runs in background.
    setReady(true);
  }, []);

  useEffect(() => {
    if (userEmail) return;
    const supabase = getSupabaseBrowserClient();
    supabase.auth.getUser().then(({ data: { user } }) => {
      if (user?.email) {
        setUserEmail(user.email);
      }
    });
  }, [userEmail]);

  const loadProjects = useCallback(async (admin?: boolean) => {
    try {
      const list = admin ? await projectsApi.listAll() : await projectsApi.list();
      setProjectList(list);
      writeCachedProjects(list);

      const savedId = localStorage.getItem(CACHE_KEY_SELECTED);
      const found = list.find((p: any) => p.id === savedId);
      if (found) {
        setCurrentProject(found);
      } else if (list.length > 0) {
        setCurrentProject(list[0]);
        localStorage.setItem(CACHE_KEY_SELECTED, list[0].id);
      } else {
        setCurrentProject(null);
      }
    } catch {
    } finally {
      setLoading(false);
      setReady(true);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const profile = await meApi.get();
        if (!active) return;
        setAuthChecked(true);
        setIsAdmin(profile.is_admin);
        if (profile.email) setUserEmail(profile.email);
        await loadProjects(profile.is_admin);
      } catch (err: any) {
        if (!active) return;
        if (err && typeof err === "object" && "status" in err && err.status === 401) {
          router.replace("/auth/login");
          return;
        }
        setAuthChecked(true);
        setLoading(false);
        setReady(true);
      }
    })();
    return () => { active = false; };
  }, [router, loadProjects]);

  useEffect(() => {
    const refreshProjects = () => {
      loadProjects(isAdmin).then(() => {
        window.dispatchEvent(new Event("projects:loaded"));
      });
    };
    window.addEventListener("projects:changed", refreshProjects);
    return () => window.removeEventListener("projects:changed", refreshProjects);
  }, [loadProjects, isAdmin]);

  function selectProject(project: any) {
    setCurrentProject(project);
    localStorage.setItem(CACHE_KEY_SELECTED, project.id);
    setShowProjectMenu(false);
  }

  async function handleLogout() {
    queryClient.clear();
    await signOut();
    router.replace("/auth/login");
  }

  const reviewEnabled = currentProject?.review_required === true;

  const { data: pendingStats } = useQuery({
    queryKey: ["pending-issues-stats", currentProject?.id],
    queryFn: () => pendingApi.stats(currentProject.id),
    enabled: !!currentProject?.id && reviewEnabled && isAuthenticated,
    refetchInterval: 30_000,
  });
  const pendingCount = pendingStats?.pending ?? 0;

  const { data: dashboardMetrics } = useQuery({
    queryKey: ["metrics-dashboard-usage", currentProject?.id],
    queryFn: () => metricsApi.dashboard(currentProject.id, { days: 365 }),
    enabled: !!currentProject?.id && isAuthenticated,
    staleTime: 60_000,
  });
  const SESSION_CAP = 500;
  const sessionsUsed = dashboardMetrics?.sessions_processed ?? 0;
  const usagePercent = Math.min(100, Math.round((sessionsUsed / SESSION_CAP) * 100));

  const mainNav = [
    { href: "/dashboard", label: "Issues", icon: LayoutDashboard, badge: 0 },
    { href: "/dashboard/context", label: "Context", icon: FileText, badge: 0 },
    { href: "/dashboard/research-agents", label: "Research Agents", icon: Microscope, badge: 0 },
    { href: "/dashboard/integrations", label: "Integrations", icon: Blocks, badge: 0 },
    ...(isAdmin
      ? [
          { href: "/dashboard/insights", label: "Insights", icon: Lightbulb, badge: 0 },
          { href: "/dashboard/legacy-issues", label: "Legacy Issues", icon: LayoutDashboard, badge: 0 },
          ...(reviewEnabled
            ? [{ href: "/dashboard/review", label: "Review", icon: ClipboardCheck, badge: pendingCount }]
            : []),
          { href: "/dashboard/audit-logs", label: "Audit Logs", icon: ScrollText, badge: 0 },
          { href: "/dashboard/metrics", label: "Metrics", icon: BarChart3, badge: 0 },
        ]
      : []),
  ];
  const adminPaths = ["/dashboard/review", "/dashboard/audit-logs", "/dashboard/metrics", "/dashboard/insights", "/dashboard/legacy-issues"];
  const isAdminRoute = adminPaths.some(p => pathname.startsWith(p));

  const canRenderWithoutProject =
    pathname.startsWith("/dashboard/settings") ||
    pathname.startsWith("/dashboard/new") ||
    pathname.startsWith("/dashboard/context") ||
    pathname.startsWith("/dashboard/research-agents") ||
    pathname.startsWith("/dashboard/integrations");

  useEffect(() => {
    if (ready && !isAdmin && isAdminRoute) {
      router.replace("/dashboard");
    }
  }, [ready, isAdmin, isAdminRoute, router]);

  useEffect(() => {
    if (ready && !loading && projectList.length === 0 && !canRenderWithoutProject) {
      router.push("/dashboard/new");
    }
  }, [ready, loading, projectList.length, canRenderWithoutProject, router]);

  return (
    <div className="min-h-screen bg-[#FAFAFA] flex flex-col md:flex-row overflow-hidden text-dark-900">
      {/* Sidebar */}
      <aside className="w-full md:w-[240px] border-b md:border-b-0 border-dark-900/10 bg-transparent flex flex-col z-20 relative shrink-0">
        {/* Logo */}
        <div className="px-5 h-16 flex items-center">
          <Link href="/" className="flex items-center gap-2 group">
            <img src="/Bugster-Logo.svg" alt="Bugster" className="h-7 w-auto transition-transform duration-200 ease-out group-hover:scale-[1.03]" />
          </Link>
        </div>

        {/* Project Selector */}
        <div className="px-3 pb-3">
          <div className="relative">
            <button
              onClick={() => setShowProjectMenu(!showProjectMenu)}
              className="w-full px-3 py-2.5 flex items-center justify-between cursor-pointer rounded-lg hover:bg-dark-900/5 transition-colors duration-150 ease-out"
            >
              <div className="flex items-center gap-2.5">
                <div className="w-6 h-6 rounded-md bg-dark-900 text-white flex items-center justify-center font-mono text-[11px] font-medium shadow-sm">
                  {currentProject?.name?.charAt(0).toUpperCase() || "P"}
                </div>
                <div className="flex flex-col text-left">
                  <span className="font-sans text-[13px] font-medium text-dark-900 leading-tight truncate max-w-[130px]">
                    {currentProject?.name || "Select project"}
                  </span>
                </div>
              </div>
              <ChevronDown className={`w-3.5 h-3.5 text-dark-600/40 transition-transform duration-150 ${showProjectMenu ? 'rotate-180' : ''}`} />
            </button>
            {showProjectMenu && (
              <div className="absolute top-full left-0 right-0 mt-1 bg-white border border-dark-900/10 rounded-xl shadow-lg shadow-dark-900/5 z-50 overflow-hidden animate-in fade-in slide-in-from-top-1 duration-150">
                {projectList.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => selectProject(p)}
                    className={`w-full text-left px-3 py-2 text-[13px] font-sans transition-colors duration-100 ${
                      currentProject?.id === p.id
                        ? "bg-dark-900/5 text-dark-900 font-medium"
                        : "text-dark-600 hover:bg-dark-900/5"
                    }`}
                  >
                    {p.name}
                  </button>
                ))}
                <Link
                  href="/dashboard/new"
                  onClick={() => setShowProjectMenu(false)}
                  className="flex items-center gap-2 w-full px-3 py-2 text-[13px] text-sky-500 hover:bg-dark-900/5 border-t border-dark-900/5 font-medium transition-colors duration-100"
                >
                  <Plus className="h-3.5 w-3.5" /> New project
                </Link>
              </div>
            )}
          </div>
        </div>

        <div className="h-px bg-dark-900/5 mx-3" />

        {/* Main Nav */}
        <nav className="flex-1 px-3 py-3 space-y-0.5">
          {mainNav.map((item) => {
            const active =
              pathname === item.href ||
              (item.href === "/dashboard" && pathname.startsWith("/dashboard/issues")) ||
              (item.href === "/dashboard" && pathname.startsWith("/dashboard/patterns")) ||
              (item.href === "/dashboard/review" && pathname.startsWith("/dashboard/review")) ||
              (item.href === "/dashboard/audit-logs" && pathname.startsWith("/dashboard/audit-logs")) ||
              (item.href === "/dashboard/metrics" && pathname.startsWith("/dashboard/metrics")) ||
              (item.href === "/dashboard/insights" && pathname.startsWith("/dashboard/insights")) ||
              (item.href === "/dashboard/legacy-issues" && pathname.startsWith("/dashboard/legacy-issues")) ||
              (item.href === "/dashboard/context" && pathname.startsWith("/dashboard/context")) ||
              (item.href === "/dashboard/research-agents" && pathname.startsWith("/dashboard/research-agents")) ||
              (item.href === "/dashboard/integrations" && pathname.startsWith("/dashboard/integrations"));
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-lg font-sans text-[13px] font-medium transition-all duration-150 ease-out ${
                  active
                    ? "bg-dark-900/5 text-dark-900"
                    : "text-dark-600 hover:text-dark-900 hover:bg-dark-900/5"
                }`}
              >
                <item.icon className={`w-4 h-4 ${active ? 'text-dark-900' : 'text-dark-600/70'}`} strokeWidth={active ? 2 : 1.5} />
                {item.label}
                {item.badge > 0 && (
                  <span className="ml-auto inline-flex items-center justify-center h-5 min-w-[20px] px-1.5 rounded-full text-[10px] font-bold bg-amber-500 text-white">
                    {item.badge}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>

        {/* Bottom */}
        <div className="px-3 pb-2 space-y-0.5">
          {currentProject && dashboardMetrics && (
            <div className="mb-4 px-3 py-2.5 bg-vanilla-50 border border-dark-900/10 rounded-lg mx-1 shadow-sm">
              <div className="flex items-center justify-between mb-2">
                <span className="text-[10px] font-mono text-dark-600/70 uppercase tracking-wider">Free Tier</span>
                <span className="text-[10px] font-mono text-dark-900 font-medium">{sessionsUsed}/{SESSION_CAP}</span>
              </div>
              <div className="w-full h-1.5 bg-dark-900/5 rounded-full overflow-hidden mb-1">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${
                    usagePercent >= 90
                      ? "bg-red-500"
                      : usagePercent >= 70
                        ? "bg-amber-500"
                        : "bg-emerald-500"
                  }`}
                  style={{ width: `${Math.max(2, usagePercent)}%` }}
                />
              </div>
              <p className="text-[9px] text-dark-600/50 mt-1.5 text-center leading-tight">
                Sessions analyzed
              </p>
            </div>
          )}
          <Link
            href="/dashboard/settings"
            className={`flex items-center gap-2.5 px-3 py-2 rounded-lg font-sans text-[13px] font-medium transition-all duration-150 ease-out ${
              pathname === "/dashboard/settings"
                ? "bg-dark-900/5 text-dark-900"
                : "text-dark-600 hover:text-dark-900 hover:bg-dark-900/5"
            }`}
          >
            <Settings className={`w-4 h-4 ${pathname === "/dashboard/settings" ? "text-dark-900" : "text-dark-600/70"}`} strokeWidth={pathname === "/dashboard/settings" ? 2 : 1.5} />
            Settings
          </Link>
        </div>

        {/* User */}
        <div className="px-3 pb-3 border-t border-dark-900/5 pt-3">
          <div className="flex items-center justify-between px-2">
            <div className="flex items-center gap-2 min-w-0">
              <div className="flex flex-col min-w-0">
                <span className="font-sans text-[13px] font-medium text-dark-900 leading-tight truncate">
                  {userEmail || "Account"}
                </span>
              </div>
            </div>
            <button
              onClick={handleLogout}
              className="text-dark-600/40 hover:text-red-500 transition-colors duration-150 cursor-pointer p-1 rounded-md hover:bg-red-50"
              title="Log out"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 flex flex-col min-h-screen md:h-screen overflow-y-auto relative z-10 bg-white md:border-l border-dark-900/10">
        {currentProject?.posthog_status === "error" && (
          <div className="bg-amber-50 border-b border-amber-200 px-6 py-3 shrink-0">
            <div className="flex items-center gap-3">
              <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
              <span className="text-sm text-amber-800 font-medium flex-1">
                {currentProject.posthog_status_message || "PostHog API key permission error detected. Please update your API key."}
              </span>
              <button
                onClick={() => clearPostHogError.mutate()}
                disabled={clearPostHogError.isPending}
                className="text-xs font-semibold text-amber-700 hover:text-amber-900 bg-amber-100 hover:bg-amber-200 px-3 py-1.5 rounded-lg transition-colors flex items-center gap-1.5 shrink-0"
              >
                {clearPostHogError.isPending && <Loader2 className="h-3 w-3 animate-spin" />}
                I&apos;ve fixed this
              </button>
            </div>
            {posthogClearError && (
              <p className="text-xs text-red-600 font-medium mt-2 ml-7">{posthogClearError}</p>
            )}
          </div>
        )}
        {(currentProject || canRenderWithoutProject) && authChecked ? (
          <ProjectContext.Provider value={currentProject}>
            <DashboardAuthContext.Provider value={{ isAdmin, isAuthenticated }}>
              {children}
            </DashboardAuthContext.Provider>
          </ProjectContext.Provider>
        ) : (
          <div className="h-full" />
        )}
      </main>
    </div>
  );
}
