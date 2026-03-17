"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import Link from "next/link";
import { isAuthenticated, signOut } from "@/lib/auth";
import { projects as projectsApi } from "@/lib/api";
import {
  BarChart3,
  Brain,
  LayoutDashboard,
  ScrollText,
  Settings,
  LogOut,
  ChevronDown,
  Plus,
  User as UserIcon,
} from "lucide-react";
import { ProjectContext } from "@/lib/project-context";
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
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const cached = readCachedProjects();
    const savedId = localStorage.getItem(CACHE_KEY_SELECTED);
    const found = cached.find((p: any) => p.id === savedId) ?? cached[0] ?? null;
    setProjectList(cached);
    setCurrentProject(found);
    setLoading(!found);
    if (found) setReady(true);
  }, []);

  useEffect(() => {
    const supabase = getSupabaseBrowserClient();
    supabase.auth.getUser().then(({ data: { user } }) => {
      if (user?.email) {
        setUserEmail(user.email);
      }
    });
  }, []);

  const loadProjects = useCallback(async () => {
    try {
      const list = await projectsApi.list();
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
      const authenticated = await isAuthenticated();
      if (!active) return;
      if (!authenticated) {
        router.replace("/auth/login");
        return;
      }
      loadProjects();
    })();
    return () => { active = false; };
  }, [router, loadProjects]);

  useEffect(() => {
    const refreshProjects = () => loadProjects();
    window.addEventListener("projects:changed", refreshProjects);
    return () => window.removeEventListener("projects:changed", refreshProjects);
  }, [loadProjects]);

  function selectProject(project: any) {
    setCurrentProject(project);
    localStorage.setItem(CACHE_KEY_SELECTED, project.id);
    setShowProjectMenu(false);
  }

  async function handleLogout() {
    await signOut();
    router.push("/auth/login");
  }

  const mainNav = [
    { href: "/dashboard", label: "Issues", icon: LayoutDashboard },
    { href: "/dashboard/memory", label: "Memory", icon: Brain },
    { href: "/dashboard/audit-logs", label: "Audit Logs", icon: ScrollText },
    { href: "/dashboard/metrics", label: "Metrics", icon: BarChart3 },
  ];
  const canRenderWithoutProject = pathname.startsWith("/dashboard/settings") || pathname.startsWith("/dashboard/memory") || pathname.startsWith("/dashboard/new");

  return (
    <div className="min-h-screen bg-vanilla-200 flex flex-col md:flex-row overflow-hidden text-dark-900">
      {/* Sidebar */}
      <aside className="w-full md:w-[240px] border-b md:border-b-0 md:border-r border-dark-900/10 bg-white flex flex-col z-20 relative shrink-0">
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
              className="w-full px-3 py-2.5 flex items-center justify-between cursor-pointer rounded-lg hover:bg-vanilla-100 transition-colors duration-150 ease-out"
            >
              <div className="flex items-center gap-2.5">
                <div className="w-7 h-7 rounded-lg bg-sky-500/10 text-sky-500 flex items-center justify-center font-mono text-xs font-bold">
                  {currentProject?.name?.charAt(0).toUpperCase() || "P"}
                </div>
                <div className="flex flex-col text-left">
                  <span className="font-sans text-[13px] font-semibold text-dark-900 leading-tight truncate max-w-[130px]">
                    {currentProject?.name || "Select project"}
                  </span>
                  <span className="font-sans text-[11px] text-dark-600/60 leading-tight">Free plan</span>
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
                        ? "bg-sky-50 text-sky-600 font-medium"
                        : "text-dark-600 hover:bg-vanilla-100"
                    }`}
                  >
                    {p.name}
                  </button>
                ))}
                <Link
                  href="/dashboard/new"
                  onClick={() => setShowProjectMenu(false)}
                  className="flex items-center gap-2 w-full px-3 py-2 text-[13px] text-sky-500 hover:bg-vanilla-100 border-t border-dark-900/5 font-medium transition-colors duration-100"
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
            const active = pathname === item.href
              || (item.href === "/dashboard" && pathname.startsWith("/dashboard/issues"))
              || (item.href === "/dashboard/audit-logs" && pathname.startsWith("/dashboard/audit-logs"))
              || (item.href === "/dashboard/metrics" && pathname.startsWith("/dashboard/metrics"))
              || (item.href === "/dashboard/memory" && pathname.startsWith("/dashboard/memory"));
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-lg font-sans text-[13px] font-medium transition-all duration-150 ease-out ${
                  active
                    ? "bg-sky-50 text-sky-600"
                    : "text-dark-600 hover:text-dark-900 hover:bg-vanilla-100"
                }`}
              >
                <item.icon className={`w-[18px] h-[18px] ${active ? 'text-sky-500' : 'text-dark-600/50'}`} strokeWidth={active ? 2 : 1.5} />
                {item.label}
              </Link>
            );
          })}
        </nav>

        {/* Bottom */}
        <div className="px-3 pb-2">
          <Link
            href="/dashboard/settings"
            className={`flex items-center gap-2.5 px-3 py-2 rounded-lg font-sans text-[13px] font-medium transition-all duration-150 ease-out ${
              pathname === "/dashboard/settings"
                ? "bg-sky-50 text-sky-600"
                : "text-dark-600 hover:text-dark-900 hover:bg-vanilla-100"
            }`}
          >
            <Settings className={`w-[18px] h-[18px] ${pathname === "/dashboard/settings" ? 'text-sky-500' : 'text-dark-600/50'}`} strokeWidth={pathname === "/dashboard/settings" ? 2 : 1.5} />
            Settings
          </Link>
        </div>

        {/* User */}
        <div className="px-3 pb-3 border-t border-dark-900/5 pt-3">
          <div className="flex items-center justify-between px-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-7 h-7 rounded-full bg-vanilla-300 flex items-center justify-center overflow-hidden font-mono font-bold text-dark-900 text-xs shrink-0">
                {userEmail ? userEmail.charAt(0).toUpperCase() : <UserIcon className="w-3.5 h-3.5 text-dark-600" />}
              </div>
              <div className="flex flex-col min-w-0">
                <span className="font-sans text-[13px] font-medium text-dark-900 leading-tight truncate">
                  {userEmail ? userEmail.split('@')[0] : "Account"}
                </span>
                {userEmail && (
                  <span className="font-sans text-[11px] text-dark-600/50 leading-tight truncate">{userEmail}</span>
                )}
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
      <main className={`flex-1 flex flex-col min-h-screen md:h-screen overflow-y-auto relative z-10 bg-vanilla-200 transition-opacity duration-300 ease-out ${ready ? 'opacity-100' : 'opacity-0'}`}>
        {currentProject || canRenderWithoutProject ? (
          <ProjectContext.Provider value={currentProject}>
            {children}
          </ProjectContext.Provider>
        ) : loading ? (
          <div className="flex flex-col items-center justify-center h-full gap-4">
            <img src="/flick-new-icon.svg" alt="Flick" className="h-10 w-10 animate-pulse" />
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Loading workspace</span>
          </div>
        ) : projectList.length === 0 ? (
          <div className="flex items-center justify-center h-full">
            <div className="text-center max-w-sm">
              <div className="w-12 h-12 rounded-xl bg-sky-50 flex items-center justify-center mx-auto mb-4">
                <Plus className="h-6 w-6 text-sky-500" />
              </div>
              <h2 className="font-mono text-lg font-semibold mb-2 text-dark-900">No projects yet</h2>
              <p className="text-dark-600/70 text-sm mb-6 font-sans leading-relaxed">
                Create a project and connect your PostHog account to get started.
              </p>
              <Link
                href="/dashboard/new"
                className="inline-flex items-center gap-2 px-5 py-2.5 bg-sky-500 text-white text-sm font-medium rounded-lg hover:bg-sky-600 transition-colors duration-150"
              >
                <Plus className="h-4 w-4" /> Create project
              </Link>
            </div>
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center h-full gap-4">
            <img src="/flick-new-icon.svg" alt="Flick" className="h-10 w-10 animate-pulse" />
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Loading workspace</span>
          </div>
        )}
      </main>
    </div>
  );
}
