"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import Link from "next/link";
import { signOut } from "@/lib/auth";
import { projects as projectsApi, pendingIssues as pendingApi, me as meApi } from "@/lib/api";
import {
  BarChart3,
  Blocks,
  ClipboardCheck,
  FileText,
  LayoutDashboard,
  ScrollText,
  Settings,
  LogOut,
  ChevronDown,
  Plus,
} from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ProjectContext } from "@/lib/project-context";
import { DashboardAuthContext } from "@/lib/dashboard-auth-context";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { motion } from "framer-motion";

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

  useEffect(() => {
    const cached = readCachedProjects();
    const savedId = localStorage.getItem(CACHE_KEY_SELECTED);
    const found = cached.find((p: any) => p.id === savedId) ?? cached[0] ?? null;
    setProjectList(cached);
    setCurrentProject(found);
    setLoading(!found);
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
      setTimeout(() => setReady(true), 50);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      const [meResult] = await Promise.allSettled([
        meApi.get(),
        loadProjects(false),
      ]);
      if (!active) return;

      if (meResult.status === "rejected") {
        const err = meResult.reason;
        if (err && typeof err === "object" && "status" in err && err.status === 401) {
          router.replace("/auth/login");
        }
        return;
      }

      if (meResult.status === "fulfilled") {
        setAuthChecked(true);
        const profile = meResult.value;
        if (profile.is_admin) {
          setIsAdmin(true);
          loadProjects(true);
        }
        if (profile.email) setUserEmail(profile.email);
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
    localStorage.removeItem(CACHE_KEY_PROJECTS);
    localStorage.removeItem(CACHE_KEY_SELECTED);
    queryClient.clear();
    await signOut();
    router.replace("/auth/login");
  }

  const reviewEnabled = currentProject?.review_required === true;

  const { data: pendingStats } = useQuery({
    queryKey: ["pending-issues-stats", currentProject?.id],
    queryFn: () => pendingApi.stats(currentProject.id),
    enabled: !!currentProject?.id && reviewEnabled && isAdmin,
    refetchInterval: 30_000,
  });
  const pendingCount = pendingStats?.pending ?? 0;

  const mainNav = [
    { href: "/dashboard", label: "Issues", icon: LayoutDashboard, badge: 0 },
    { href: "/dashboard/context", label: "Context", icon: FileText, badge: 0 },
    { href: "/dashboard/integrations", label: "Integrations", icon: Blocks, badge: 0 },
    ...(isAdmin
      ? [
          ...(reviewEnabled
            ? [{ href: "/dashboard/review", label: "Review", icon: ClipboardCheck, badge: pendingCount }]
            : []),
          { href: "/dashboard/audit-logs", label: "Audit Logs", icon: ScrollText, badge: 0 },
          { href: "/dashboard/metrics", label: "Metrics", icon: BarChart3, badge: 0 },
        ]
      : []),
  ];
  const adminPaths = ["/dashboard/review", "/dashboard/audit-logs", "/dashboard/metrics"];
  const isAdminRoute = adminPaths.some(p => pathname.startsWith(p));

  const canRenderWithoutProject =
    pathname.startsWith("/dashboard/settings") ||
    pathname.startsWith("/dashboard/new") ||
    pathname.startsWith("/dashboard/context") ||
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
            <img src="/flick-new-logo.svg" alt="Flick" className="h-7 w-auto transition-transform duration-200 ease-out group-hover:scale-[1.03]" />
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
              (item.href === "/dashboard/review" && pathname.startsWith("/dashboard/review")) ||
              (item.href === "/dashboard/audit-logs" && pathname.startsWith("/dashboard/audit-logs")) ||
              (item.href === "/dashboard/metrics" && pathname.startsWith("/dashboard/metrics")) ||
              (item.href === "/dashboard/context" && pathname.startsWith("/dashboard/context")) ||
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
      <main className={`flex-1 flex flex-col min-h-screen md:h-screen overflow-y-auto relative z-10 bg-white md:border-l border-dark-900/10 transition-opacity duration-300 ease-out ${ready && authChecked ? 'opacity-100' : 'opacity-0'}`}>
        {!authChecked ? (
          <div className="flex flex-col items-center justify-center h-full gap-4">
            <div className="relative w-16 h-16 flex items-center justify-center -rotate-45 mb-2">
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 50% 0 0)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: -2,
                  x: 2
                }}
                animate={{ opacity: [0, 1, 1, 0, 0] }}
                transition={{ duration: 2, repeat: Infinity, times: [0, 0.1, 0.4, 0.5, 1], ease: "linear" }}
              />
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 0 0 50%)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: 10,
                  x: -10
                }}
                animate={{ opacity: [0, 0, 1, 1, 0] }}
                transition={{ duration: 2, repeat: Infinity, times: [0, 0.5, 0.6, 0.9, 1], ease: "linear" }}
              />
            </div>
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Loading workspace</span>
          </div>
        ) : (currentProject || canRenderWithoutProject) ? (
          <ProjectContext.Provider value={currentProject}>
            <DashboardAuthContext.Provider value={{ isAdmin }}>
              {children}
            </DashboardAuthContext.Provider>
          </ProjectContext.Provider>
        ) : loading ? (
          <div className="flex flex-col items-center justify-center h-full gap-4">
            <div className="relative w-16 h-16 flex items-center justify-center -rotate-45 mb-2">
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 50% 0 0)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: -2,
                  x: 2
                }}
                animate={{ opacity: [0, 1, 1, 0, 0] }}
                transition={{ duration: 2, repeat: Infinity, times: [0, 0.1, 0.4, 0.5, 1], ease: "linear" }}
              />
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 0 0 50%)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: 10,
                  x: -10
                }}
                animate={{ opacity: [0, 0, 1, 1, 0] }}
                transition={{ duration: 2, repeat: Infinity, times: [0, 0.5, 0.6, 0.9, 1], ease: "linear" }}
              />
            </div>
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Loading workspace</span>
          </div>
        ) : projectList.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full gap-4">
            <img src="/flick-new-icon.svg" alt="Flick" className="h-10 w-10 animate-pulse" />
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Redirecting to setup...</span>
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center h-full gap-4">
            <div className="relative w-16 h-16 flex items-center justify-center -rotate-45 mb-2">
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 50% 0 0)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: -2,
                  x: 2
                }}
                animate={{ opacity: [0, 1, 1, 0, 0] }}
                transition={{ duration: 2, repeat: Infinity, times: [0, 0.1, 0.4, 0.5, 1], ease: "linear" }}
              />
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 0 0 50%)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: 10,
                  x: -10
                }}
                animate={{ opacity: [0, 0, 1, 1, 0] }}
                transition={{ duration: 2, repeat: Infinity, times: [0, 0.5, 0.6, 0.9, 1], ease: "linear" }}
              />
            </div>
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Loading workspace</span>
          </div>
        )}
      </main>
    </div>
  );
}
