import { Activity, BookOpen, ClipboardList, History, LayoutDashboard, LogOut, MessageSquare, Mic, Settings, SlidersHorizontal, Stethoscope } from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useSession } from "../stores/session";
import { SafetyBanner } from "./SafetyBanner";

const sections = [
  {
    title: "Workspace",
    links: [
      { to: "/", label: "Dashboard", icon: LayoutDashboard, roles: ["admin", "operator", "viewer"] },
      { to: "/chat", label: "Healthcare chat", icon: MessageSquare, roles: ["admin", "operator", "viewer"] },
      { to: "/voice", label: "Voice assistant", icon: Mic, roles: ["admin", "operator", "viewer"] },
      { to: "/consultation", label: "Patient consultation", icon: ClipboardList, roles: ["admin", "operator", "viewer"] },
      { to: "/simulation", label: "AI Patient Simulation", icon: Stethoscope, roles: ["admin", "operator", "viewer"] },
    ],
  },
  {
    title: "Records",
    links: [
      { to: "/conversations", label: "Conversation history", icon: History, roles: ["admin", "operator", "viewer"] },
      { to: "/knowledge", label: "Knowledge base", icon: BookOpen, roles: ["admin", "operator", "viewer"] },
    ],
  },
  {
    title: "Administration",
    links: [
      { to: "/providers", label: "AI providers", icon: SlidersHorizontal, roles: ["admin"] },
      { to: "/usage", label: "Usage", icon: Activity, roles: ["admin", "operator"] },
      { to: "/settings", label: "System settings", icon: Settings, roles: ["admin"] },
    ],
  },
];

function initials(name: string | undefined) {
  const parts = (name || "User").trim().split(/\s+/).slice(0, 2);
  return parts.map((part) => part[0]?.toUpperCase() || "").join("") || "U";
}

export function Shell({ children }: { children: ReactNode }) {
  const user = useSession((state) => state.user);
  const setUser = useSession((state) => state.setUser);
  const navigate = useNavigate();
  const location = useLocation();
  const chatLayout =
    location.pathname === "/chat" ||
    location.pathname.startsWith("/chat/") ||
    /^\/consultation\/[^/]+$/.test(location.pathname) ||
    /^\/simulation\/[^/]+$/.test(location.pathname);

  async function logout() {
    await api("/auth/logout", { method: "POST" });
    setUser(null);
    navigate(0);
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-paper">
      <SafetyBanner />
      <div className="flex min-h-0 flex-1">
        <aside className="flex w-[248px] shrink-0 flex-col border-r border-line bg-white">
          <div className="flex items-center gap-3 px-5 py-5">
            <div className="grid h-9 w-9 place-items-center rounded-xl bg-tide text-sm font-extrabold text-white">N</div>
            <div className="min-w-0">
              <p className="truncate text-[15px] font-extrabold leading-tight text-ink">Northwind</p>
              <p className="text-[12px] leading-4 text-[#667085]">Voice assistant</p>
            </div>
          </div>
          <nav className="custom-scrollbar flex-1 overflow-y-auto pb-4">
            {sections.map((section) => {
              const links = section.links.filter((link) => user && link.roles.includes(user.role));
              if (!links.length) return null;
              return (
                <div key={section.title} className="mb-3">
                  <p className="px-5 py-2 text-[11px] font-bold uppercase tracking-[0.06em] text-[#667085]">{section.title}</p>
                  {links.map((link) => (
                    <NavLink
                      key={link.to}
                      to={link.to}
                      end={link.to === "/"}
                      className={({ isActive }) =>
                        `mx-3 flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                          isActive
                            ? "bg-mist font-semibold text-tideDark"
                            : "text-[#3d4f69] hover:bg-mist hover:text-tideDark"
                        }`
                      }
                    >
                      <link.icon size={18} strokeWidth={1.75} />
                      {link.label}
                    </NavLink>
                  ))}
                </div>
              );
            })}
          </nav>
          <div className="shrink-0 border-t border-line p-3">
            <div className="flex items-center gap-3 rounded-2xl bg-[#F9FAFB] px-3 py-2.5">
              <div className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-tide text-sm font-bold text-white">
                {initials(user?.full_name)}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-bold leading-tight text-ink">{user?.full_name}</p>
                <p className="truncate text-[11px] capitalize text-[#667085]">{user?.role}</p>
              </div>
              <button type="button" className="rounded-lg p-2 text-[#667085] hover:bg-white hover:text-tideDark" onClick={() => void logout()} aria-label="Sign out">
                <LogOut size={16} />
              </button>
            </div>
          </div>
        </aside>
        <main className={chatLayout ? "flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" : "custom-scrollbar min-h-0 min-w-0 flex-1 overflow-y-auto p-6"}>
          {children}
        </main>
      </div>
    </div>
  );
}
