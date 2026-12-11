import { useEffect, useRef, useState } from "react";
import { Link, Navigate, Outlet, useLocation, useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import * as Dialog from "@radix-ui/react-dialog";
import { useSession } from "./session";
import { LanguageSwitch, LoginForm } from "../pages/Login";
import { Icon } from "../shared/ui/Icon";
import type { IconName } from "../shared/ui/Icon";
import { Failure, Loading } from "../shared/ui/States";
import styles from "./Shell.module.css";

type NavItem = { to: string; icon: IconName; label: string; exact?: boolean };

const mainItems: NavItem[] = [{ to: "/", icon: "overview", label: "overview", exact: true }];
const directionItems: NavItem[] = [
  { to: "/adaptation", icon: "adaptation", label: "adaptation" },
  { to: "/team", icon: "team", label: "team" },
  { to: "/exits", icon: "exits", label: "exits" },
];
const toolItems: NavItem[] = [
  { to: "/automation", icon: "mail", label: "automation" },
  { to: "/employees", icon: "users", label: "directory" },
  { to: "/surveys", icon: "search", label: "allSurveys" },
  { to: "/actions", icon: "actions", label: "actions" },
];
const systemItems: NavItem[] = [{ to: "/settings", icon: "settings", label: "settings" }];


function ThemeSwitch() {
  const [dark, setDark] = useState(() => {
    try {
      const saved = localStorage.getItem("kadro-theme") === "dark";
      if (saved) document.documentElement.dataset.theme = "dark";
      return saved;
    } catch {
      return false;
    }
  });

  useEffect(() => {
    if (dark) {
      document.documentElement.dataset.theme = "dark";
    } else {
      delete document.documentElement.dataset.theme;
    }
    try {
      localStorage.setItem("kadro-theme", dark ? "dark" : "light");
    } catch {
      /* Storage is optional. */
    }
  }, [dark]);

  return (
    <button
      type="button"
      className="secondary icon-button"
      aria-label={dark ? "Светлая тема" : "Тёмная тема"}
      title={dark ? "Светлая тема" : "Тёмная тема"}
      onClick={() => setDark((prev) => !prev)}
      style={{ padding: "6px 9px", minWidth: 36, display: "inline-flex", alignItems: "center", justifyContent: "center" }}
    >
      {dark ? (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
        </svg>
      ) : (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
        </svg>
      )}
    </button>
  );
}

function Navigation({ close }: { close?: () => void }) {
  const { t, i18n } = useTranslation();
  const location = useLocation();
  const isKk = i18n.language === "kk";

  function renderLinks(items: NavItem[]) {
    return items.map(({ to, icon, label, exact }) => {
      const active = exact ? location.pathname === to : location.pathname.startsWith(to);
      return (
        <Link key={to} to={to} aria-current={active ? "page" : undefined} onClick={close}>
          <Icon name={icon} size={18} />
          {t(label)}
        </Link>
      );
    });
  }

  const divider = { height: "1px", background: "var(--line)", margin: "12px 4px" };
  const groupLabel = { fontSize: "0.7rem", fontWeight: 600, letterSpacing: "0.06em", color: "var(--muted)", padding: "8px 12px 4px", textTransform: "uppercase" as const };

  return (
    <nav className={styles.nav} aria-label={t("navigation")}>
      {renderLinks(mainItems)}
      <div style={groupLabel}>{isKk ? "БАҒЫТТАР" : "НАПРАВЛЕНИЯ"}</div>
      {renderLinks(directionItems)}
      <div style={divider} />
      {renderLinks(toolItems)}
      <div style={divider} />
      {renderLinks(systemItems)}
    </nav>
  );
}

export default function Shell() {
  const session = useSession();
  const { t } = useTranslation();
  const location = useLocation();
  const navigate = useNavigate();
  const [menu, setMenu] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [exitMessage, setExitMessage] = useState("");
  const seenUser = useRef<string | null>(null);

  useEffect(() => {
    const id = session.identity?.user.id;
    if (!id) return;
    const previous = seenUser.current;
    seenUser.current = id;
    if (previous && previous !== id) navigate("/", { replace: true });
  }, [session.identity?.user.id, navigate]);

  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      const main = document.getElementById("main-content");
      (main?.querySelector<HTMLElement>("h1") ?? main)?.focus();
      window.scrollTo?.(0, 0);
    });
    return () => cancelAnimationFrame(frame);
  }, [location.pathname]);

  if (session.loading) return <Loading />;
  if (session.error && !session.identity) return <Failure error={session.error} retry={session.retry} />;
  if (!session.identity) return <Navigate to="/login" state={{ from: location.pathname + location.search }} replace />;

  const identity = session.identity;
  const allItems = [...mainItems, ...directionItems, ...toolItems, ...systemItems];
  const current = allItems.find(({ to, exact }) => (exact ? location.pathname === to : location.pathname.startsWith(to)));

  async function logout() {
    if (
      [...session.buffers.values()].some(
        (buffer) => typeof buffer === "object" && buffer !== null && "inFlight" in buffer && buffer.inFlight
      )
    ) {
      setExitMessage(t("editorWaitLogout"));
      return;
    }
    setExitMessage("");
    if (session.buffers.size && !window.confirm(t("unsavedCopy"))) return;
    try {
      await session.logout();
      navigate("/login", { replace: true });
    } catch (failure) {
      setError(failure);
    }
  }

  return (
    <div className={styles.shell} key={identity.user.id}>
      <a className="skip-link" href="#main-content">{t("skip")}</a>
      <aside className={styles.sidebar}>
        <Link to="/" className="brand" aria-label="Kadro">
          <img
            src="/brand/kadro-logo.png"
            alt="Kadro"
            className="brand-logo-light"
            style={{ height: 30, width: "auto" }}
          />
          <img
            src="/brand/kadro-logo-dark.png"
            alt="Kadro"
            className="brand-logo-dark"
            style={{ height: 30, width: "auto" }}
          />
        </Link>
        <Navigation />
      </aside>
      <div className={styles.body}>
        <header className={styles.topbar}>
          <Dialog.Root open={menu} onOpenChange={setMenu}>
            <Dialog.Trigger asChild>
              <button className={`secondary icon-button ${styles.mobileTrigger}`} aria-label={t("menu")}>
                <Icon name="menu" />
              </button>
            </Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Overlay className="dialog-overlay" />
              <Dialog.Content className={styles.mobileMenu}>
                <div className={styles.mobileHeading}>
                  <Dialog.Title>Kadro</Dialog.Title>
                  <Dialog.Close asChild>
                    <button className="secondary icon-button" aria-label={t("closeMenu")}>
                      <Icon name="close" />
                    </button>
                  </Dialog.Close>
                </div>
                <Dialog.Description className="sr-only">{t("workspace")}</Dialog.Description>
                <Navigation close={() => setMenu(false)} />
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
          <div className={styles.breadcrumb}>
            <span>{identity.demo_mode ? "Керуен Лаб" : t("workspace")}</span>
            <span>/</span>
            <span>{t(current?.label ?? "overview")}</span>
          </div>
          <div className={styles.account}>
            <ThemeSwitch />
            <LanguageSwitch />
            <span className={styles.avatar}>{identity.user.email.slice(0, 2).toUpperCase()}</span>
            <div className={styles.accountText}>
              <strong>{identity.user.email}</strong>
              <span>{t(identity.user.is_admin ? "admin" : "hr")}</span>
            </div>
            <button className="quiet-button" onClick={logout}>{t("logout")}</button>
          </div>
        </header>
        <main id="main-content" tabIndex={-1} className={styles.main}>
          {exitMessage && <p className="notice" role="alert">{exitMessage}</p>}
          {error != null && <Failure error={error} />}
          <Outlet key={identity.user.id} />
        </main>
      </div>
      <Dialog.Root open={session.expired}>
        <Dialog.Portal>
          <Dialog.Overlay className="dialog-overlay" />
          <Dialog.Content
            className="dialog-content"
            onEscapeKeyDown={(event) => event.preventDefault()}
            onPointerDownOutside={(event) => event.preventDefault()}
          >
            <Dialog.Title>{t("sessionExpired")}</Dialog.Title>
            <Dialog.Description>{t("reauthCopy")}</Dialog.Description>
            <LoginForm reauth />
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}