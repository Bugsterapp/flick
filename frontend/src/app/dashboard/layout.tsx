"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import Link from "next/link";
import { isAuthenticated, signOut } from "@/lib/auth";
import { projects as projectsApi } from "@/lib/api";
import {
  Activity,
  BarChart3,
  Brain,
  LayoutDashboard,
  ScrollText,
  Settings,
  LogOut,
  ChevronDown,
  Plus,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";
import { ProjectContext } from "@/lib/project-context";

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
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    const cached = readCachedProjects();
    const savedId = localStorage.getItem(CACHE_KEY_SELECTED);
    const found = cached.find((p: any) => p.id === savedId) ?? cached[0] ?? null;
    setProjectList(cached);
    setCurrentProject(found);
    setLoading(!found);
    setHydrated(true);
  }, []);
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);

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

  const nav = [
    { href: "/dashboard", label: "Issues", icon: LayoutDashboard },
    { href: "/dashboard/memory", label: "Memory", icon: Brain },
    { href: "/dashboard/audit-logs", label: "Audit Logs (Internal)", icon: ScrollText },
    { href: "/dashboard/metrics", label: "Metrics (Internal)", icon: BarChart3 },
    { href: "/dashboard/settings", label: "Settings", icon: Settings },
  ];
  const canRenderWithoutProject = pathname.startsWith("/dashboard/settings") || pathname.startsWith("/dashboard/memory");

  return (
    <div className="min-h-screen flex bg-bugster-bg">
      {/* Sidebar */}
      <aside className={`${isSidebarOpen ? 'w-60' : 'w-16'} bg-[#FFF] border-r border-bugster-dark flex flex-col transition-all duration-300`}>
        <div className="p-4 border-b border-bugster-dark flex items-center justify-between">
          <Link href="/dashboard" className={`flex items-center gap-2 font-mono font-bold text-xl text-bugster-dark tracking-tight ${!isSidebarOpen && 'hidden'}`}>
            <Activity className="h-6 w-6 text-bugster-blue shrink-0" />
            flick
          </Link>
          {!isSidebarOpen && (
            <Link href="/dashboard" className="mx-auto flex items-center justify-center">
              <Activity className="h-6 w-6 text-bugster-blue" />
            </Link>
          )}
          <button
            onClick={() => setIsSidebarOpen(!isSidebarOpen)}
            className={`text-bugster-dark hover:text-bugster-blue transition-colors ${!isSidebarOpen && 'hidden'}`}
          >
            <PanelLeftClose className="h-5 w-5" />
          </button>
        </div>

        {/* Toggle open button when closed */}
        {!isSidebarOpen && (
          <div className="p-4 border-b border-bugster-dark flex justify-center">
            <button
              onClick={() => setIsSidebarOpen(true)}
              className="text-bugster-dark hover:text-bugster-blue transition-colors"
            >
              <PanelLeftOpen className="h-5 w-5" />
            </button>
          </div>
        )}

        {/* Project selector */}
        <div className="p-4 border-b border-bugster-dark">
          <div className="relative">
            <button
              onClick={() => setShowProjectMenu(!showProjectMenu)}
              className={`w-full flex items-center ${isSidebarOpen ? 'justify-between px-3' : 'justify-center px-0'} py-2 text-sm border border-bugster-dark bg-[#FFF] rounded hover:bg-bugster-yellow/20 transition-colors`}
              title={!isSidebarOpen ? currentProject?.name || "Select project" : undefined}
            >
              {isSidebarOpen ? (
                <>
                  <span className="truncate font-medium text-bugster-dark">
                    {currentProject?.name || "Select project"}
                  </span>
                  <ChevronDown className="h-4 w-4 shrink-0 text-bugster-dark" />
                </>
              ) : (
                <span className="font-bold text-bugster-dark">
                  {currentProject?.name?.charAt(0).toUpperCase() || "P"}
                </span>
              )}
            </button>
            {showProjectMenu && (
              <div className={`absolute top-full ${isSidebarOpen ? 'left-0 right-0' : 'left-full ml-2 w-48'} mt-1 bg-[#FFF] border border-bugster-dark rounded shadow-lg z-50 overflow-hidden`}>
                {projectList.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => selectProject(p)}
                    className="w-full text-left px-3 py-2 text-sm text-bugster-dark hover:bg-bugster-yellow/20 border-b border-bugster-dark/10 last:border-0"
                  >
                    {p.name}
                  </button>
                ))}
                <Link
                  href="/dashboard/settings?tab=project"
                  onClick={() => setShowProjectMenu(false)}
                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-bugster-blue hover:bg-bugster-yellow/20 border-t border-bugster-dark font-medium"
                >
                  <Plus className="h-3 w-3" /> New project
                </Link>
              </div>
            )}
          </div>
        </div>

        {/* Nav links */}
        <nav className="flex-1 p-4 space-y-2">
          {nav.map((item) => {
            const active = pathname === item.href
              || (item.href === "/dashboard" && pathname.startsWith("/dashboard/issues"))
              || (item.href === "/dashboard/audit-logs" && pathname.startsWith("/dashboard/audit-logs"))
              || (item.href === "/dashboard/metrics" && pathname.startsWith("/dashboard/metrics"))
              || (item.href === "/dashboard/memory" && pathname.startsWith("/dashboard/memory"));
            return (
              <Link
                key={item.href}
                href={item.href}
                title={!isSidebarOpen ? item.label : undefined}
                className={`flex items-center ${isSidebarOpen ? 'gap-2 px-3' : 'justify-center px-0'} py-2 text-sm rounded transition-all border ${
                  active
                    ? "bg-bugster-blue text-white border-bugster-dark shadow-[2px_2px_0px_0px_#1A1A1A] font-semibold"
                    : "text-bugster-dark border-transparent hover:border-bugster-dark hover:bg-bugster-yellow/20 font-medium"
                }`}
              >
                <item.icon className={`h-4 w-4 shrink-0 ${active ? 'text-white' : 'text-bugster-dark'}`} />
                {isSidebarOpen && item.label}
              </Link>
            );
          })}
        </nav>

        {/* Logout */}
        <div className="p-4 border-t border-bugster-dark">
          <button
            onClick={handleLogout}
            title={!isSidebarOpen ? "Log out" : undefined}
            className={`flex items-center ${isSidebarOpen ? 'gap-2 px-3' : 'justify-center px-0'} w-full py-2 text-sm font-medium text-bugster-red border border-transparent hover:border-bugster-red hover:bg-red-50 rounded transition-colors`}
          >
            <LogOut className="h-4 w-4 shrink-0" />
            {isSidebarOpen && "Log out"}
          </button>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 overflow-auto">
        {currentProject || canRenderWithoutProject ? (
          <ProjectContext.Provider value={currentProject}>
            {children}
          </ProjectContext.Provider>
        ) : loading ? (
          <div className="flex items-center justify-center h-full text-gray-400">
            Loading...
          </div>
        ) : projectList.length === 0 ? (
          <div className="flex items-center justify-center h-full">
            <div className="text-center">
              <h2 className="text-xl font-semibold mb-2">No projects yet</h2>
              <p className="text-gray-500 text-sm mb-4">
                Create a project and connect your PostHog account to get started.
              </p>
              <Link
                href="/dashboard/settings?tab=project"
                className="inline-flex items-center gap-2 px-4 py-2 bg-brand-600 text-white text-sm font-medium rounded-lg hover:bg-brand-700"
              >
                <Plus className="h-4 w-4" /> Create project
              </Link>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-center h-full text-gray-400">
            Loading...
          </div>
        )}
      </main>
    </div>
  );
}
