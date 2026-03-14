"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import Link from "next/link";
import { isAuthenticated, signOut } from "@/lib/auth";
import { projects as projectsApi } from "@/lib/api";
import {
  Activity,
  LayoutDashboard,
  Settings,
  LogOut,
  ChevronDown,
  Plus,
} from "lucide-react";
import { ProjectContext } from "@/lib/project-context";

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

  const loadProjects = useCallback(async () => {
    try {
      const list = await projectsApi.list();
      setProjectList(list);
      // Auto-select first project or from localStorage
      const savedId = localStorage.getItem("currentProjectId");
      const found = list.find((p: any) => p.id === savedId);
      if (found) {
        setCurrentProject(found);
      } else if (list.length > 0) {
        setCurrentProject(list[0]);
        localStorage.setItem("currentProjectId", list[0].id);
      }
    } catch {
      // Will redirect via API client if 401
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
    localStorage.setItem("currentProjectId", project.id);
    setShowProjectMenu(false);
  }

  async function handleLogout() {
    await signOut();
    router.push("/auth/login");
  }

  const nav = [
    { href: "/dashboard", label: "Issues", icon: LayoutDashboard },
    { href: "/dashboard/settings", label: "Settings", icon: Settings },
  ];
  const canRenderWithoutProject = pathname.startsWith("/dashboard/settings");

  return (
    <div className="min-h-screen flex">
      {/* Sidebar */}
      <aside className="w-60 bg-white border-r flex flex-col">
        <div className="p-4 border-b">
          <Link href="/dashboard" className="flex items-center gap-2 font-bold">
            <Activity className="h-5 w-5 text-brand-600" />
            UX Monitor
          </Link>
        </div>

        {/* Project selector */}
        <div className="p-3 border-b">
          <div className="relative">
            <button
              onClick={() => setShowProjectMenu(!showProjectMenu)}
              className="w-full flex items-center justify-between px-3 py-2 text-sm bg-gray-50 rounded-lg hover:bg-gray-100"
            >
              <span className="truncate font-medium">
                {currentProject?.name || "Select project"}
              </span>
              <ChevronDown className="h-4 w-4 shrink-0 text-gray-400" />
            </button>
            {showProjectMenu && (
              <div className="absolute top-full left-0 right-0 mt-1 bg-white border rounded-lg shadow-lg z-10">
                {projectList.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => selectProject(p)}
                    className="w-full text-left px-3 py-2 text-sm hover:bg-gray-50 first:rounded-t-lg last:rounded-b-lg"
                  >
                    {p.name}
                  </button>
                ))}
                <Link
                  href="/dashboard/settings?tab=project"
                  onClick={() => setShowProjectMenu(false)}
                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-brand-600 hover:bg-gray-50 border-t"
                >
                  <Plus className="h-3 w-3" /> New project
                </Link>
              </div>
            )}
          </div>
        </div>

        {/* Nav links */}
        <nav className="flex-1 p-3 space-y-1">
          {nav.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-2 px-3 py-2 text-sm rounded-lg ${
                  active
                    ? "bg-brand-50 text-brand-700 font-medium"
                    : "text-gray-600 hover:bg-gray-50"
                }`}
              >
                <item.icon className="h-4 w-4" />
                {item.label}
              </Link>
            );
          })}
        </nav>

        {/* Logout */}
        <div className="p-3 border-t">
          <button
            onClick={handleLogout}
            className="flex items-center gap-2 w-full px-3 py-2 text-sm text-gray-600 hover:bg-gray-50 rounded-lg"
          >
            <LogOut className="h-4 w-4" />
            Log out
          </button>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 overflow-auto">
        {currentProject || canRenderWithoutProject ? (
          <ProjectContext.Provider value={currentProject}>
            {children}
          </ProjectContext.Provider>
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
