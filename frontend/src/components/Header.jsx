import { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  Loader2,
  LogIn,
  LogOut,
  MessageSquareText,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Sun,
  User,
} from "lucide-react";
import { useAuth } from "../context/useAuth";
import { Badge } from "./ui";
import { useTheme } from "../lib/theme";
import { SIDEBAR_ID } from "./Sidebar";

// White-on-red controls for the brand bar.
const ON_BRAND_GHOST =
  "inline-flex items-center gap-1.5 rounded-lg border border-white/35 bg-white/10 px-2.5 py-1.5 text-xs font-medium text-on-brand hover:bg-white/20 disabled:opacity-60";

// SATIM brand bar: sidebar toggle, logo and title on the left; theme, account and Ask SATIM on the right.
// Its height is --header-h (index.css) so the sidebar can sit right below it.
export default function Header({ askOpen, onToggleAsk, sidebarOpen, onToggleSidebar }) {
  const { user, category, isSupervisor, authLoading, openSignIn, logout } = useAuth();
  const { theme, toggle: toggleTheme } = useTheme();
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const userMenuRef = useRef(null);

  useEffect(() => {
    if (!userMenuOpen) return;
    const onPointerDown = (e) => {
      if (userMenuRef.current && !userMenuRef.current.contains(e.target)) {
        setUserMenuOpen(false);
      }
    };
    const onKey = (e) => {
      if (e.key === "Escape") setUserMenuOpen(false);
    };
    window.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [userMenuOpen]);

  const roleBadgeLabel = isSupervisor
    ? "Supervisor"
    : user?.role === "manager" && category
      ? `Manager — ${category}`
      : "Manager";

  const handleLogout = async () => {
    setUserMenuOpen(false);
    await logout();
  };

  return (
    <header className="no-print sticky top-0 z-30 h-(--header-h) bg-brand text-on-brand shadow-md">
      <div className="flex h-full items-center justify-between gap-3 px-3 sm:px-4">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onToggleSidebar}
            aria-expanded={sidebarOpen}
            aria-controls={SIDEBAR_ID}
            aria-label={sidebarOpen ? "Hide navigation" : "Show navigation"}
            title={sidebarOpen ? "Hide navigation" : "Show navigation"}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-on-brand hover:bg-white/15"
          >
            {sidebarOpen ? (
              <PanelLeftClose className="h-5 w-5" aria-hidden />
            ) : (
              <PanelLeftOpen className="h-5 w-5" aria-hidden />
            )}
          </button>
          <img
            src="/satim-logo.png"
            alt="SATIM"
            width="66"
            height="64"
            className="h-12 w-auto shrink-0 rounded-lg ring-1 ring-white/25 sm:h-16"
          />
          <div className="min-w-0 leading-tight">
            <p className="text-sm font-semibold leading-tight sm:truncate sm:text-lg">Payment Anomaly Intelligence</p>
            <p className="hidden truncate text-xs text-white/85 sm:block">Merchant activity monitoring</p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            title={theme === "dark" ? "Light theme" : "Dark theme"}
            className={ON_BRAND_GHOST}
          >
            {theme === "dark" ? (
              <Sun className="h-3.5 w-3.5" aria-hidden />
            ) : (
              <Moon className="h-3.5 w-3.5" aria-hidden />
            )}
            <span className="hidden sm:inline">{theme === "dark" ? "Light" : "Dark"}</span>
          </button>
          {!user ? (
            <button
              type="button"
              onClick={() => openSignIn()}
              disabled={authLoading}
              aria-label="Sign in"
              className={ON_BRAND_GHOST}
            >
              {authLoading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
              ) : (
                <LogIn className="h-3.5 w-3.5" aria-hidden />
              )}
              <span className="hidden sm:inline">Sign in</span>
            </button>
          ) : (
            <div className="relative" ref={userMenuRef}>
              <button
                type="button"
                onClick={() => setUserMenuOpen((prev) => !prev)}
                aria-expanded={userMenuOpen}
                aria-haspopup="menu"
                className="inline-flex max-w-[220px] items-center gap-1.5 rounded-full border border-white/35 bg-white/10 py-1 pl-2.5 pr-2 text-xs text-on-brand hover:bg-white/20"
              >
                <User className="h-3.5 w-3.5 shrink-0" aria-hidden />
                <span className="truncate font-medium">{user.username}</span>
                <span className="hidden shrink-0 rounded-full bg-white/20 px-1.5 py-0.5 text-[10px] font-semibold sm:inline-block">
                  {roleBadgeLabel}
                </span>
                <ChevronDown className="h-3 w-3 shrink-0 opacity-80" aria-hidden />
              </button>
              {userMenuOpen ? (
                <div
                  role="menu"
                  className="absolute right-0 z-40 mt-1.5 w-56 rounded-xl border border-line bg-surface p-2 shadow-2xl"
                >
                  <div className="border-b border-line/70 px-2.5 py-2">
                    <p className="truncate text-xs font-semibold text-fg">{user.username}</p>
                    <div className="mt-1">
                      <Badge tone={isSupervisor ? "green" : "blue"}>{roleBadgeLabel}</Badge>
                    </div>
                  </div>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={handleLogout}
                    className="mt-1 flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-fg hover:bg-surface-2"
                  >
                    <LogOut className="h-3.5 w-3.5 text-muted" aria-hidden />
                    <span>Sign out</span>
                  </button>
                </div>
              ) : null}
            </div>
          )}
          <button
            type="button"
            onClick={onToggleAsk}
            aria-pressed={askOpen}
            aria-label="Ask SATIM"
            className="inline-flex items-center gap-1.5 rounded-lg bg-white px-3 py-1.5 text-xs font-semibold text-brand shadow-sm hover:bg-white/90 sm:text-sm"
          >
            <MessageSquareText className="h-4 w-4 shrink-0" aria-hidden />
            <span className="hidden sm:inline">Ask SATIM</span>
          </button>
        </div>
      </div>
    </header>
  );
}
