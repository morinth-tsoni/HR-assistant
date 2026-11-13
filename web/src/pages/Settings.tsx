import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { NavLink, useParams } from "react-router";
import { useTranslation } from "react-i18next";
import { ApiError, request } from "../api";
import { useSession, useWorkspaceQuery } from "../app/session";
import { Empty, Failure, Loading } from "../shared/ui/States";
import { NavigationGuard } from "../shared/ui/NavigationGuard";
import { PageHeading } from "./Workspace";
import styles from "./Workspace.module.css";

type HRUser = { id: string; email: string; is_admin: boolean; is_active: boolean };
function HRUsers() {
  const { t } = useTranslation(); const session = useSession(), client = useQueryClient();
  const query = useWorkspaceQuery<HRUser[]>("/admin/hr-users", session.identity?.user.is_admin);
  const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [message, setMessage] = useState("");
  const dirty = !!(email || password);
  useEffect(() => { if (dirty) session.buffers.set("settings-hr", true); else session.buffers.delete("settings-hr"); return () => { session.buffers.delete("settings-hr"); }; }, [dirty, session.buffers]);
  const mutation = useMutation({ mutationFn: ({ id, body }: { id?: string; body: unknown }) => {
    if (!session.auth) throw new Error("Session is locked");
    return request<HRUser>(`/admin/hr-users${id ? "/" + id : ""}`, { method: id ? "PATCH" : "POST", csrf: session.auth.csrf_token, body });
  }, onSuccess: (_, variables) => { setMessage(t(variables.id ? "saved" : "accountCreated")); if (!variables.id) { setEmail(""); setPassword(""); } void client.invalidateQueries({ queryKey: ["workspace"] }); void client.invalidateQueries({ queryKey: ["session"] }); } });
  if (!session.identity?.user.is_admin) return <Empty title={t("noAccess")} description={t("noAccessCopy")} />;
  function create(event: FormEvent) { event.preventDefault(); if (!mutation.isPending) mutation.mutate({ body: { email, password } }); }
  function change(user: HRUser, body: unknown) { if (window.confirm(t("accountConfirm"))) mutation.mutate({ id: user.id, body }); }
  return <div className="stack"><NavigationGuard dirty={dirty} onDiscard={() => { setEmail(""); setPassword(""); }} /><section className="panel"><h2>{t("hrUsers")}</h2><p>{t("roleHint")}</p>{message && <p role="status" className="success-note">{message}</p>}{mutation.error && <p role="alert" className="error">{t(mutation.variables?.id ? "accountError" : mutation.error instanceof ApiError && mutation.error.status === 409 ? "emailExists" : "accountCreateError")}</p>}{query.isPending ? <Loading /> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : query.data.map((user) => <article className={styles.user} key={user.id}><div><strong>{user.email}</strong><small>{t(user.is_admin ? "admin" : "hr")}</small><span className={`badge ${user.is_active ? "status-published" : "status-closed"}`}>{t(user.is_active ? "active" : "inactive")}</span></div><div className="actions"><button className="secondary" disabled={mutation.isPending} onClick={() => change(user, { is_active: !user.is_active })}>{t(user.is_active ? "disable" : "enable")}</button><button className="quiet-button" disabled={mutation.isPending} onClick={() => change(user, { is_admin: !user.is_admin })}>{t(user.is_admin ? "makeHr" : "makeAdmin")}</button></div></article>)}</section>
    <section className="panel"><h2>{t("addHr")}</h2><form className="stack" onSubmit={create}><label>{t("email")}<input type="email" required maxLength={320} autoComplete="off" value={email} onChange={(event) => setEmail(event.target.value)} /></label><label>{t("newPassword")}<input type="password" required minLength={12} maxLength={1024} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} /></label><p className="optional">{t("passwordHint")}</p><div><button disabled={mutation.isPending}>{t("addHr")}</button></div></form></section></div>;
}
export default function Settings() {
  const { tab = "company" } = useParams(); const { t } = useTranslation();
  return <><PageHeading title={t("settings")} /><div className={styles.settingsLayout}><nav className={styles.settingsNav} aria-label={t("settings")}>{[["company", "company"], ["hr", "hrUsers"], ["ai-data", "aiData"]].map(([path, label]) => <NavLink key={path} to={`/settings/${path}`}>{t(label)}</NavLink>)}</nav><div>{tab === "hr" ? <HRUsers /> : tab === "company" ? <section className="panel"><h2>{t("company")}</h2><p>{t("companyCopy")}</p><p className="optional">{t("companyNote")}</p></section> : tab === "ai-data" ? <section className="panel"><h2>{t("aiData")}</h2><p>{t("aiCopy")}</p><div className="notice">{t("syntheticCopy")}</div></section> : <Empty title={t("notFound")} description={t("missingCopy")} />}</div></div></>;
}
