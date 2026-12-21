import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { BookOpen, Library, LogIn, LogOut, Menu, Mic2, PlayCircle, PlusCircle, Settings, User as UserIcon, X } from "lucide-react";
import { APP } from "../../config/app";
import { useT } from "../../i18n";
import { useAuth } from "../../stores/auth";
import { useSettings } from "../../stores/settings";
import { ButtonLink, IconButton } from "../ui/Button";
import { ToastViewport, toast } from "../ui/Toast";
import { errorMessage } from "../../lib/api";
import { ServerStatus } from "./ServerStatus";

export function Logo() {
  return (
    <Link to="/" className="flex items-center gap-2.5 font-semibold tracking-tight" aria-label={`${APP.name} — acasă`}>
      <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden="true">
        <defs>
          <linearGradient id="logo-g" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#a78bfa" />
            <stop offset="1" stopColor="#6d28d9" />
          </linearGradient>
        </defs>
        <rect width="32" height="32" rx="8" fill="url(#logo-g)" />
        <g stroke="#fff" strokeWidth="1.6" strokeLinecap="round">
          <path d="M9 8v16M14 8v16M19 8v16M24 8v16" opacity=".55" />
          <path d="M7 13h19" />
        </g>
        <circle cx="14" cy="17.5" r="2.6" fill="#fff" />
        <circle cx="19" cy="21" r="2.6" fill="#fff" />
      </svg>
      <span className="text-lg">{APP.name}</span>
    </Link>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const t = useT();
  const theme = useSettings((s) => s.theme);
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => setMenuOpen(false), [location.pathname]);

  const links = [
    { to: "/catalog", label: t.nav.catalog, icon: Library },
    { to: "/player", label: t.nav.player, icon: PlayCircle },
    { to: "/analysis", label: t.nav.analysis, icon: Mic2 },
    { to: "/chords", label: t.nav.dictionary, icon: BookOpen },
  ];

  const onLogout = async () => {
    try {
      await logout();
      toast.info(t.auth.loggedOut);
      navigate("/");
    } catch (error) {
      toast.error(errorMessage(error));
    }
  };

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${isActive ? "bg-accent-soft text-accent-strong" : "text-muted hover:bg-surface-2 hover:text-text"}`;

  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-accent focus:px-4 focus:py-2 focus:text-on-accent">
        {t.nav.skip}
      </a>
      <header className="sticky top-0 z-40 border-b border-border bg-bg/85 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-4 px-4">
          <Logo />
          <nav className="ml-4 hidden items-center gap-1 lg:flex" aria-label="Navigare principală">
            {links.map(({ to, label, icon: Icon }) => (
              <NavLink key={to} to={to} className={navClass}>
                <Icon size={16} aria-hidden="true" />
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto hidden items-center gap-2 lg:flex">
            <ButtonLink to="/editor/new" size="sm" variant="secondary">
              <PlusCircle size={16} aria-hidden="true" />
              {t.nav.contribute}
            </ButtonLink>
            <NavLink to="/settings" className={navClass} aria-label={t.nav.settings} title={t.nav.settings}>
              <Settings size={18} aria-hidden="true" />
            </NavLink>
            {user ? (
              <>
                <NavLink to="/profile" className={navClass}>
                  <UserIcon size={16} aria-hidden="true" />
                  {user.display_name || user.username}
                </NavLink>
                <IconButton label={t.nav.logout} onClick={onLogout}>
                  <LogOut size={18} />
                </IconButton>
              </>
            ) : (
              <ButtonLink to="/login" size="sm" state={{ from: location.pathname }}>
                <LogIn size={16} aria-hidden="true" />
                {t.nav.login}
              </ButtonLink>
            )}
          </div>
          <IconButton label={t.nav.menu} className="ml-auto lg:hidden" onClick={() => setMenuOpen((v) => !v)} aria-expanded={menuOpen}>
            {menuOpen ? <X size={20} /> : <Menu size={20} />}
          </IconButton>
        </div>
        {menuOpen && (
          <nav className="animate-fade-in border-t border-border px-4 py-3 lg:hidden" aria-label="Navigare mobilă">
            <div className="flex flex-col gap-1">
              {[...links, { to: "/editor/new", label: t.nav.contribute, icon: PlusCircle }, { to: "/settings", label: t.nav.settings, icon: Settings }].map(
                ({ to, label, icon: Icon }) => (
                  <NavLink key={to} to={to} className={navClass}>
                    <Icon size={16} aria-hidden="true" />
                    {label}
                  </NavLink>
                ),
              )}
              {user ? (
                <>
                  <NavLink to="/profile" className={navClass}>
                    <UserIcon size={16} aria-hidden="true" />
                    {t.nav.profile}
                  </NavLink>
                  <button onClick={onLogout} className={navClass({ isActive: false })}>
                    <LogOut size={16} aria-hidden="true" />
                    {t.nav.logout}
                  </button>
                </>
              ) : (
                <NavLink to="/login" className={navClass}>
                  <LogIn size={16} aria-hidden="true" />
                  {t.nav.login}
                </NavLink>
              )}
            </div>
          </nav>
        )}
      </header>
      <ServerStatus />
      <main id="main" className="mx-auto w-full max-w-7xl flex-1 px-4 py-8">
        {children}
      </main>
      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-6 text-xs text-muted">
          <p>
            {APP.name} · {t.footer.note}
          </p>
          <a href="/api/docs" className="hover:text-text">
            {t.footer.api}
          </a>
        </div>
      </footer>
      <ToastViewport />
    </div>
  );
}
