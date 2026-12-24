/** Header pieces shared by the planner and the account/fleet pages. */
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { auth } from "../lib/auth";
import { Link } from "../lib/Link";
import { navigate, usePath } from "../lib/router";
import { useSession } from "../lib/useSession";
import { useTheme } from "../lib/theme";
import { AlertsBell } from "./Alerts";
import { LanguageSwitcher } from "./LanguageSwitcher";

export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden>
      <rect width="32" height="32" rx="7" fill="#1d1d1f" />
      <path d="M7 24 L13.5 8 M25 24 L18.5 8" fill="none" stroke="#f2b632" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M16 11v3M16 18v3" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

/** The server names a non-production deployment in the page (see backend config/urls.py). */
const STAGING = document.querySelector('meta[name="lanecast-env"]')?.getAttribute("content") === "staging";

export function Brand({ tagline }: { tagline?: string }) {
  const { t } = useTranslation();
  return (
    <span className="flex items-center gap-2.5">
      <Link to="/" className="flex items-center gap-3 rounded-lg focus-visible:outline-2 focus-visible:outline-accent">
        <LogoMark />
        <span>
          <span className="block font-display text-[19px] font-semibold leading-none">Lanecast</span>
          {tagline && (
            // On a phone the staging badge takes the tagline's room.
            <span className={`mt-0.5 text-[12.5px] text-muted ${STAGING ? "hidden sm:block" : "block"}`}>{tagline}</span>
          )}
        </span>
      </Link>
      {STAGING && (
        <span
          title={t("env.stagingHint")}
          className="rounded-full border border-amber/40 bg-amber-soft px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-ink-2"
        >
          {t("env.staging")}
        </span>
      )}
    </span>
  );
}

export function ThemeButton({ theme, onToggle }: { theme: "light" | "dark"; onToggle: () => void }) {
  const { t } = useTranslation();
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-label={theme === "dark" ? t("theme.toLight") : t("theme.toDark")}
      title={theme === "dark" ? t("theme.light") : t("theme.dark")}
      className="grid size-9 place-items-center rounded-full text-ink-2 transition hover:bg-hover hover:text-ink"
    >
      {theme === "dark" ? (
        <svg
          viewBox="0 0 24 24"
          width="17"
          height="17"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          aria-hidden
        >
          <circle cx="12" cy="12" r="4.2" />
          <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
        </svg>
      ) : (
        <svg
          viewBox="0 0 24 24"
          width="17"
          height="17"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />
        </svg>
      )}
    </button>
  );
}

function initials(nameOrEmail: string): string {
  const parts = nameOrEmail
    .split("@")[0]
    .split(/[\s._-]+/)
    .filter(Boolean);
  return (parts.length > 1 ? parts[0][0] + parts[1][0] : nameOrEmail.slice(0, 2)).toUpperCase();
}

/** Sign-in link, or the signed-in person's menu. */
export function AccountMenu() {
  const { t } = useTranslation();
  const { status, user, active, refresh, can } = useSession();
  const path = usePath();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (status === "loading") return <span className="size-9 animate-pulse rounded-full bg-sand" aria-hidden />;
  if (!user) {
    const next = path === "/" ? "" : `?next=${encodeURIComponent(path)}`;
    return (
      <Link
        to={`/login${next}`}
        className="inline-flex h-8 items-center whitespace-nowrap rounded-full bg-accent px-4 text-[13.5px] font-medium text-white transition hover:bg-accent-hover"
      >
        {t("auth.signIn")}
      </Link>
    );
  }

  const signOut = async () => {
    setBusy(true);
    try {
      await auth.logout();
    } finally {
      // Trips kept for offline use on the driver screen don't outlive the session on a shared phone.
      Object.keys(localStorage)
        .filter((k) => k.startsWith("lanecast:driver:"))
        .forEach((k) => localStorage.removeItem(k));
      await refresh();
      setBusy(false);
      setOpen(false);
      navigate("/");
    }
  };

  const item = "flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-start text-[13.5px] hover:bg-hover";
  return (
    <div ref={root} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("account.menu")}
        onClick={() => setOpen((o) => !o)}
        className="grid size-9 place-items-center rounded-full bg-ink-2 text-[12.5px] font-semibold text-on-ink ring-offset-2 ring-offset-panel transition hover:ring-2 hover:ring-line-2"
      >
        {initials(user.full_name || user.email)}
      </button>
      {open && (
        <div
          role="menu"
          className="absolute end-0 top-11 z-30 w-64 animate-rise rounded-2xl border border-line bg-panel p-1.5 shadow-float"
        >
          <div className="border-b border-line px-3 pb-2.5 pt-1.5">
            <p className="truncate font-semibold">{user.full_name || user.email.split("@")[0]}</p>
            <p className="truncate text-[12.5px] text-muted" dir="ltr">
              {user.email}
            </p>
            {active && <p className="mt-1 truncate text-[12px] text-ink-2">{active.organization.name}</p>}
          </div>
          <div className="py-1">
            <Link role="menuitem" to="/" className={item} onClick={() => setOpen(false)}>
              {t("nav.planner")}
            </Link>
            <Link
              role="menuitem"
              to={active ? "/fleet" : "/onboarding"}
              className={item}
              onClick={() => setOpen(false)}
            >
              {t("nav.fleet")}
            </Link>
            {can("trips.drive") && (
              <Link role="menuitem" to="/driver" className={item} onClick={() => setOpen(false)}>
                {t("nav.driver")}
              </Link>
            )}
            <Link role="menuitem" to="/account" className={item} onClick={() => setOpen(false)}>
              {t("nav.account")}
            </Link>
            <Link role="menuitem" to="/help" className={item} onClick={() => setOpen(false)}>
              {t("nav.help")}
            </Link>
          </div>
          <div className="border-t border-line pt-1">
            <button role="menuitem" type="button" className={`${item} text-danger`} disabled={busy} onClick={signOut}>
              {t("auth.signOut")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Header + page body for everything except the full-screen planner. */
export function AppShell({ children, nav }: { children: ReactNode; nav?: ReactNode }) {
  const { t } = useTranslation();
  const [theme, toggleTheme] = useTheme();
  return (
    <div className="min-h-dvh bg-paper font-sans text-sm leading-snug text-ink antialiased">
      <header className="sticky top-0 z-20 border-b border-line bg-panel/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-4 px-4 md:px-6">
          <Brand />
          <nav className="ms-4 hidden items-center gap-1 sm:flex" aria-label={t("nav.main")}>
            <TopLink to="/">{t("nav.planner")}</TopLink>
            <TopLink to="/fleet">{t("nav.fleet")}</TopLink>
          </nav>
          <div className="ms-auto flex items-center gap-2">
            {nav}
            <LanguageSwitcher />
            <ThemeButton theme={theme} onToggle={toggleTheme} />
            <AlertsBell />
            <AccountMenu />
          </div>
        </div>
      </header>
      {children}
    </div>
  );
}

function TopLink({ to, children }: { to: string; children: ReactNode }) {
  const path = usePath();
  const current = to === "/" ? path === "/" : path.startsWith(to);
  return (
    <Link
      to={to}
      aria-current={current ? "page" : undefined}
      className={`rounded-full px-3.5 py-1.5 font-medium transition ${current ? "bg-sand text-ink" : "text-ink-2 hover:text-ink"}`}
    >
      {children}
    </Link>
  );
}
