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
  BookOpen,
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

  useEffect(() => {
    const cached = readCachedProjects();
    const savedId = localStorage.getItem(CACHE_KEY_SELECTED);
    const found = cached.find((p: any) => p.id === savedId) ?? cached[0] ?? null;
    setProjectList(cached);
    setCurrentProject(found);
    setLoading(!found);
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
      // Will redirect via API client if 401
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      const authenticated = await isAuthenticated();
      if (!active) {
        return;
      }
      if (!authenticated) {
        router.replace("/auth/login");
        return;
      }
      loadProjects();
    })();
    return () => {
      active = false;
    };
  }, [router, loadProjects]);

  useEffect(() => {
    const refreshProjects = () => {
      loadProjects();
    };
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
  const canRenderWithoutProject = pathname.startsWith("/dashboard/settings") || pathname.startsWith("/dashboard/memory");

  return (
    <div className="min-h-screen bg-vanilla-200 flex flex-col md:flex-row overflow-hidden text-dark-900">
      {/* Sidebar */}
      <aside className="w-full md:w-[260px] border-b md:border-b-0 md:border-r border-dark-900/10 bg-vanilla-100 flex flex-col z-20 relative shrink-0">
        <div className="p-6 h-[88px] flex items-center">
          <Link href="/" className="flex items-center gap-2 group">
            <img src="/flick-new-logo.svg" alt="Flick Logo" className="h-10 w-auto transition-transform group-hover:scale-105" />
          </Link>
        </div>

        {/* Project Selector */}
        <div className="px-4 py-2">
          <div className="relative">
            <button
              onClick={() => setShowProjectMenu(!showProjectMenu)}
              className="w-full mb-2 px-3 py-2 flex items-center justify-between cursor-pointer rounded-lg hover:bg-dark-900/5 transition-colors border border-transparent"
            >
              <div className="flex items-center gap-3">
                <div className="w-6 h-6 rounded bg-sky-100 text-sky-500 flex items-center justify-center font-mono text-xs font-bold border border-sky-200">
                  {currentProject?.name?.charAt(0).toUpperCase() || "P"}
                </div>
                <div className="flex flex-col text-left">
                  <span className="font-sans text-sm font-semibold text-dark-900 leading-tight truncate max-w-[140px]">
                    {currentProject?.name || "Select project"}
                  </span>
                  <span className="font-sans text-xs text-dark-600 leading-tight">Free Plan</span>
                </div>
              </div>
              <ChevronDown className="w-4 h-4 text-dark-600" />
            </button>
            {showProjectMenu && (
              <div className="absolute top-full left-0 right-0 mt-1 bg-white border border-dark-900/10 rounded-flick shadow-lg z-50 overflow-hidden">
                {projectList.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => selectProject(p)}
                    className={`w-full text-left px-3 py-2 text-sm font-sans hover:bg-vanilla-200 transition-colors ${currentProject?.id === p.id ? 'bg-vanilla-200 font-semibold text-dark-900' : 'text-dark-600'}`}
                  >
                    {p.name}
                  </button>
                ))}
                <Link
                  href="/dashboard/settings?tab=project"
                  onClick={() => setShowProjectMenu(false)}
                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-sky-500 hover:bg-vanilla-200 border-t border-dark-900/10 font-medium transition-colors"
                >
                  <Plus className="h-3 w-3" /> New project
                </Link>
              </div>
            )}
          </div>
        </div>

        {/* Main Nav */}
        <nav className="flex-1 px-4 space-y-1">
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
                className={`flex items-center gap-3 px-3 py-2 rounded-lg font-sans text-sm font-medium transition-colors ${
                  active
                    ? "bg-vanilla-200 text-dark-900"
                    : "text-dark-600 hover:text-dark-900 hover:bg-vanilla-200/50"
                }`}
              >
                <item.icon className={`w-4 h-4 ${active ? 'text-sky-500' : 'opacity-70'}`} />
                {item.label}
              </Link>
            );
          })}
        </nav>

        {/* Bottom Nav */}
        <div className="px-4 pb-4 space-y-1">
          <Link
            href="/dashboard/settings"
            className={`flex items-center gap-3 px-3 py-2 rounded-lg font-sans text-sm font-medium transition-colors ${
              pathname === "/dashboard/settings"
                ? "bg-vanilla-200 text-dark-900"
                : "text-dark-600 hover:text-dark-900 hover:bg-vanilla-200/50"
            }`}
          >
            <Settings className={`w-4 h-4 ${pathname === "/dashboard/settings" ? 'text-sky-500' : 'opacity-70'}`} />
            Settings
          </Link>
        </div>

        {/* User Profile & Logout */}
        <div className="p-4 border-t border-dark-900/10">
          <div className="flex items-center justify-between rounded-lg px-2 py-2">
            <div className="flex items-center gap-3">
              <div className="w-8 h-8 rounded-full bg-vanilla-300 flex items-center justify-center overflow-hidden border border-dark-900/10 font-mono font-bold text-dark-900 text-sm">
                {userEmail ? userEmail.charAt(0).toUpperCase() : <UserIcon className="w-4 h-4 text-dark-600" />}
              </div>
              <div className="flex flex-col">
                <span className="font-sans text-sm font-semibold text-dark-900 leading-tight truncate w-32">
                  {userEmail ? userEmail.split('@')[0] : "Account"}
                </span>
                {userEmail && (
                  <span className="font-sans text-xs text-dark-600 leading-tight truncate w-32">{userEmail}</span>
                )}
              </div>
            </div>
            <button
              onClick={handleLogout}
              className="text-dark-600 hover:text-red-500 transition-colors cursor-pointer"
              title="Log out"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 flex flex-col min-h-screen md:h-screen overflow-y-auto relative z-10 bg-vanilla-200">
        {currentProject || canRenderWithoutProject ? (
          <ProjectContext.Provider value={currentProject}>
            {children}
          </ProjectContext.Provider>
        ) : loading ? (
          <div className="flex items-center justify-center h-full text-dark-600">
            Loading...
          </div>
        ) : projectList.length === 0 ? (
          <div className="flex items-center justify-center h-full">
            <div className="text-center">
              <h2 className="font-mono text-xl font-semibold mb-2 text-dark-900">No projects yet</h2>
              <p className="text-dark-600 text-sm mb-4 font-sans">
                Create a project and connect your PostHog account to get started.
              </p>
              <Link
                href="/dashboard/settings?tab=project"
                className="inline-flex items-center gap-2 px-4 py-2 bg-sky-500 text-dark-900 text-sm font-mono font-medium uppercase tracking-wider rounded-flick border border-dark-900 hover:bg-sky-300 transition-colors"
              >
                <Plus className="h-4 w-4" /> Create project
              </Link>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-center h-full text-dark-600">
            Loading...
          </div>
        )}
      </main>
    </div>
  );
}
