import { useEffect, useRef, useState } from "react";
import { Link, Navigate, Outlet, useLocation, useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import * as Dialog from "@radix-ui/react-dialog";
import { useSession, useWorkspaceQuery } from "./session";
import { directions } from "../features/surveys/directions";
import { LanguageSwitch, LoginForm } from "../pages/Login";
import { Icon } from "../shared/ui/Icon";
import type { IconName } from "../shared/ui/Icon";
import { Failure, Loading } from "../shared/ui/States";
import styles from "./Shell.module.css";

const sections: { to: string; name: IconName }[] = [{ to: "/", name: "overview" }, { to: "/adaptation", name: "adaptation" }, { to: "/team", name: "team" }, { to: "/exits", name: "exits" }, { to: "/actions", name: "actions" }, { to: "/settings", name: "settings" }];
function Navigation({ close, activePath }: { close?: () => void; activePath?: string }) {
  const { t } = useTranslation(); const location = useLocation();
  return <nav className={styles.nav} aria-label={t("navigation")}>{sections.map(({ to, name }) => <Link key={to} to={to} aria-current={(activePath === to || (to === "/" ? location.pathname === "/" : location.pathname.startsWith(to))) ? "page" : undefined} onClick={close}><Icon name={name} />{t(name)}</Link>)}</nav>;
}
export default function Shell() {
  const session = useSession(); const { t } = useTranslation(); const location = useLocation(); const navigate = useNavigate();
  const [menu, setMenu] = useState(false); const [error, setError] = useState<unknown>(null);
  const [exitMessage, setExitMessage] = useState("");
  const match = location.pathname.match(/^\/(surveys|cases)\/([^/]+)/);
  const entity = useWorkspaceQuery<{ scenario?: string; case_type?: string }>(match ? `/${match[1]}/${encodeURIComponent(match[2])}` : "/navigation", !!match && match[2] !== "new");
  const activePath = directions.find((direction) => direction.scenario === (entity.data?.scenario ?? entity.data?.case_type ?? new URLSearchParams(location.search).get("scenario")))?.path;
  const seenUser = useRef<string | null>(null);
  useEffect(() => {
    const id = session.identity?.user.id;
    if (!id) return;
    const previous = seenUser.current; seenUser.current = id;
    if (previous && previous !== id) navigate("/", { replace: true });
  }, [session.identity?.user.id, navigate]);
  useEffect(() => {
    const frame = requestAnimationFrame(() => { const main = document.getElementById("main-content"); (main?.querySelector<HTMLElement>("h1") ?? main)?.focus(); window.scrollTo?.(0, 0); });
    return () => cancelAnimationFrame(frame);
  }, [location.pathname]);
  if (session.loading) return <Loading />;
  if (session.error && !session.identity) return <Failure error={session.error} retry={session.retry} />;
  if (!session.identity) return <Navigate to="/login" state={{ from: location.pathname + location.search }} replace />;
  const identity = session.identity;
  const current = sections.find(({ to }) => to !== "/" && (location.pathname.startsWith(to) || activePath === to));
  async function logout() {
    if ([...session.buffers.values()].some((buffer) => typeof buffer === "object" && buffer !== null && "inFlight" in buffer && buffer.inFlight)) { setExitMessage(t("editorWaitLogout")); return; }
    setExitMessage("");
    if (session.buffers.size && !window.confirm(t("unsavedCopy"))) return;
    try { await session.logout(); navigate("/login", { replace: true }); } catch (failure) { setError(failure); }
  }
  return <div className={styles.shell} key={identity.user.id}>
    <a className="skip-link" href="#main-content">{t("skip")}</a>
    <aside className={styles.sidebar}><Link to="/" className="brand"><span className="brand-mark"><Icon name="overview" /></span>HR Platform</Link><div className={styles.company}>{t("workspace")}<strong>{t("synthetic")}</strong></div><Navigation activePath={activePath} /><div className={styles.footer}>{t("syntheticCopy")}</div></aside>
    <div className={styles.body}><header className={styles.topbar}>
      <Dialog.Root open={menu} onOpenChange={setMenu}><Dialog.Trigger asChild><button className={`secondary icon-button ${styles.mobileTrigger}`} aria-label={t("menu")}><Icon name="menu" /></button></Dialog.Trigger><Dialog.Portal><Dialog.Overlay className="dialog-overlay" /><Dialog.Content className={styles.mobileMenu}><div className={styles.mobileHeading}><Dialog.Title>HR Platform</Dialog.Title><Dialog.Close asChild><button className="secondary icon-button" aria-label={t("closeMenu")}><Icon name="close" /></button></Dialog.Close></div><Dialog.Description className="sr-only">{t("workspace")}</Dialog.Description><Navigation activePath={activePath} close={() => setMenu(false)} /></Dialog.Content></Dialog.Portal></Dialog.Root>
      <div className={styles.breadcrumb}><span>{t("workspace")}</span><span>/</span><span>{t(current?.name ?? "overview")}</span></div>
      <div className={styles.account}><LanguageSwitch /><span className={styles.avatar}>{identity.user.email.slice(0, 2).toUpperCase()}</span><div className={styles.accountText}><strong>{identity.user.email}</strong><span>{t(identity.user.is_admin ? "admin" : "hr")}</span></div><button className="quiet-button" onClick={logout}>{t("logout")}</button></div>
    </header><div className={styles.banner}><span /><strong>{t(identity.demo_mode ? "demo" : "synthetic")}</strong></div>
      <main id="main-content" tabIndex={-1} className={styles.main}>{exitMessage && <p className="notice" role="alert">{exitMessage}</p>}{error != null && <Failure error={error} />}<Outlet key={identity.user.id} /></main>
    </div>
    <Dialog.Root open={session.expired}><Dialog.Portal><Dialog.Overlay className="dialog-overlay" /><Dialog.Content className="dialog-content" onEscapeKeyDown={(event) => event.preventDefault()} onPointerDownOutside={(event) => event.preventDefault()}><Dialog.Title>{t("sessionExpired")}</Dialog.Title><Dialog.Description>{t("reauthCopy")}</Dialog.Description><LoginForm reauth /></Dialog.Content></Dialog.Portal></Dialog.Root>
  </div>;
}
