import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { request } from "../api";
import type { Survey } from "../api";
import { useSession, useWorkspaceQuery } from "../app/session";
import { directions } from "../features/surveys/directions";
import type { Direction } from "../features/surveys/directions";
import { choiceDraft, editable, historical } from "../features/surveys/rules";
import { Empty, Failure, Loading, Status } from "../shared/ui/States";
import { Icon } from "../shared/ui/Icon";
import styles from "./Workspace.module.css";

export function PageHeading({ title, copy, create }: { title: string; copy?: string; create?: string }) {
  const { t } = useTranslation(); return <div className={styles.intro}><div><h1 tabIndex={-1}>{title}</h1>{copy && <p>{copy}</p>}</div>{create && <Link className="button" to={create}><Icon name="plus" size={18} />{t("newSurvey")}</Link>}</div>;
}
export function DirectionTabs({ direction }: { direction: Direction }) {
  const { t } = useTranslation(); return <nav className={styles.tabs} aria-label={t(direction.name)}><NavLink to={direction.path} end>{t("directionOverview")}</NavLink>{direction.scenario !== "pulse" && <NavLink to={`${direction.path}/cases`}>{t("cases")}</NavLink>}<NavLink to={`${direction.path}/surveys`}>{t("surveys")}</NavLink></nav>;
}
export function Dashboard() {
  const { t } = useTranslation(); const query = useWorkspaceQuery<Survey[]>("/surveys");
  return <><PageHeading title={t("overviewTitle")} copy={t("overviewCopy")} create="/surveys/new" />{query.isPending ? <Loading /> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : <>
    <p className={styles.period}>{t("allTime")}</p><div className={styles.directions}>{directions.map((direction, index) => { const surveys = query.data.filter((item) => item.scenario === direction.scenario); return <section className={`${styles.direction} tone-${direction.color}`} key={direction.scenario}><div className={styles.directionTop}><span className={styles.directionIcon}><Icon name={direction.name} size={23} /></span><span>0{index + 1}</span></div><h2>{t(direction.name)}</h2><p>{t(direction.description)}</p><div className={styles.counts}>{(["draft", "published", "closed"] as const).map((status, i) => <div key={status}><strong>{surveys.filter((survey) => survey.status === status).length}</strong><span>{t(["drafts", "collecting", "completed"][i])}</span></div>)}</div><Link to={direction.path}>{t("openDirection")}<Icon name="arrow" size={16} /></Link></section>; })}</div>
    <div className={styles.bottom}><section className={styles.box}><div className={styles.boxHead}><div><h2>{t("currentWork")}</h2><p>{t("currentWorkCopy")}</p></div><Link to="/surveys">{t("allSurveys")}</Link></div>{query.data.length === 0 ? <Empty title={t("noWork")} description={t("noWorkCopy")} to="/adaptation" action={t("chooseDirection")} /> : <ul className={styles.recent}>{query.data.slice(0, 5).map((survey) => <li key={survey.id}><Link to={`/surveys/${survey.id}/overview`}><span>{survey.title}<small>{t(directions.find((direction) => direction.scenario === survey.scenario)?.name ?? "historical")}</small></span><Status status={survey.status} /></Link></li>)}</ul>}</section>
    <section className={styles.box}><div className={styles.boxHead}><h2>{t("signals")}</h2></div><div className={styles.signal}><span className={styles.signalIcon}><Icon name="team" /></span><h3>{t("noSignals")}</h3><p>{t("noSignalsCopy")}</p></div></section></div>
  </>}</>;
}
export function DirectionPage({ direction }: { direction: Direction }) {
  const { t } = useTranslation(); const query = useWorkspaceQuery<Survey[]>("/surveys");
  return <><PageHeading title={t(direction.name)} copy={t(direction.description)} create={`/surveys/new?scenario=${direction.scenario}`} /><DirectionTabs direction={direction} />{query.isPending ? <Loading /> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : <section className={styles.box}><Empty title={t("directionEmpty")} description={t("directionEmptyCopy")} to={`${direction.path}/surveys`} action={t("goSurveys")} /><ul className={styles.recent}>{query.data.filter((survey) => survey.scenario === direction.scenario && survey.status === "closed").map((survey) => <li key={survey.id}><Link to={`/surveys/${survey.id}/results`}><span>{survey.title}</span><span>{t("report")} →</span></Link></li>)}</ul></section>}</>;
}
export function useSurveyOperations() {
  const session = useSession(); const client = useQueryClient();
  return useMutation({ mutationFn: async ({ survey, action }: { survey: Survey; action: "publish" | "close" | "delete" | "demo-responses" }) => {
    if (!session.auth) throw new Error("Session is locked");
    return request<Survey | { created: number }>(`/surveys/${survey.id}${action === "delete" ? "?expected_revision=" + survey.revision : "/" + action}`, { method: action === "delete" ? "DELETE" : "POST", csrf: session.auth.csrf_token, ...(action === "demo-responses" ? { body: { count: 12, seed: 42 } } : action === "publish" ? { body: { expected_revision: survey.revision } } : {}) });
  }, onSuccess: () => { void client.invalidateQueries({ queryKey: ["workspace"] }); } });
}
export function SurveyCard({ survey }: { survey: Survey }) {
  const { t, i18n } = useTranslation(); const operations = useSurveyOperations(); const session = useSession(); const [generated, setGenerated] = useState(false);
  const direction = directions.find((item) => item.scenario === survey.scenario);
  async function act(action: "publish" | "close" | "delete" | "demo-responses", confirmation: string) {
    if (!window.confirm(t(confirmation))) return;
    await operations.mutateAsync({ survey, action }).then(() => { if (action === "demo-responses") setGenerated(true); }).catch(() => {});
  }
  return <article className={styles.surveyCard}><div><Status status={survey.status} /><h2>{survey.title}</h2><p>{t(direction?.name ?? "historical")} · {t("questionCount", { count: survey.questions.length })}</p><p>{t("updated")}: {new Intl.DateTimeFormat(i18n.language === "kk" ? "kk-KZ" : "ru-RU").format(new Date(survey.updated_at))}</p>{generated && <p role="status">{t("generated", { count: 12 })}</p>}{operations.error && <Failure error={operations.error} />}</div><div className={styles.cardActions}>
    <Link className="button secondary" aria-label={`${t(editable(survey) ? "edit" : "view")}: ${survey.title}`} to={`/surveys/${survey.id}/${editable(survey) ? "questions" : "overview"}`}>{t(editable(survey) ? "edit" : "view")}</Link>
    {survey.status === "draft" && <><button disabled={operations.isPending || historical(survey) || choiceDraft(survey) || survey.scenario === "exit"} onClick={() => { void act("publish", "publishConfirm"); }}>{t("publish")}</button><button className="danger" disabled={operations.isPending} aria-label={`${t("deleteDraft")}: ${survey.title}`} onClick={() => { void act("delete", "deleteConfirm"); }}>{t("deleteDraft")}</button></>}
    {survey.status === "published" && <><Link className="button secondary" to={`/surveys/${survey.id}/collection`}>{t("collectionTab")}</Link>{session.identity?.demo_mode && <button className="secondary" disabled={operations.isPending || generated} onClick={() => { void act("demo-responses", "generateConfirm"); }}>{t("generate")}</button>}<button className="secondary" disabled={operations.isPending} onClick={() => { void act("close", "closeConfirm"); }}>{t("closeCollection")}</button></>}
    {survey.status === "closed" && <Link className="button" aria-label={`${t("report")}: ${survey.title}`} to={`/surveys/${survey.id}/results`}>{t("report")}</Link>}
  </div></article>;
}
export function SurveyList({ direction }: { direction?: Direction }) {
  const { t } = useTranslation(); const query = useWorkspaceQuery<Survey[]>("/surveys"); const [params, setParams] = useSearchParams();
  const search = params.get("q") ?? "", status = params.get("status") ?? "";
  const rows = query.data?.filter((survey) => (!direction || survey.scenario === direction.scenario) && (!search || survey.title.toLocaleLowerCase().includes(search.toLocaleLowerCase())) && (!status || survey.status === status)) ?? [];
  function filter(key: string, value: string) { setParams((previous) => { const next = new URLSearchParams(previous); if (value) next.set(key, value); else next.delete(key); return next; }, { replace: true }); }
  return <><PageHeading title={t(direction?.name ?? "allSurveys")} copy={direction ? t(direction.description) : undefined} create={`/surveys/new${direction ? "?scenario=" + direction.scenario : ""}`} />{direction && <DirectionTabs direction={direction} />}
    <div className={styles.filters}><label>{t("search")}<input type="search" value={search} onChange={(event) => filter("q", event.target.value)} /></label><label>{t("status")}<select aria-label={t("status")} value={status} onChange={(event) => filter("status", event.target.value)}><option value="">{t("anyStatus")}</option>{(["draft", "published", "closed"] as const).map((value) => <option value={value} key={value}>{t(value)}</option>)}</select></label><button className="secondary" disabled={query.isFetching} onClick={() => { void query.refetch(); }}>{t("refresh")}</button></div>
    {query.isPending ? <Loading /> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : rows.length ? <div className={styles.surveyList}>{rows.map((survey) => <SurveyCard key={survey.id} survey={survey} />)}</div> : search || status ? <Empty title={t("noMatches")} description={t("noMatchesCopy")} to={direction ? `${direction.path}/surveys` : "/surveys"} action={t("reset")} /> : <Empty title={t("noSurveys")} description={t("noSurveysCopy")} />}
  </>;
}
export type CaseRead = { id: string; case_type: "onboarding" | "exit"; person_name: string; event_date: string; department: string | null; context: string | null; invitations: { id: string; survey_id: string }[] };
export function Cases({ direction }: { direction: Direction }) {
  const { t, i18n } = useTranslation(); const query = useWorkspaceQuery<CaseRead[]>("/cases"); const rows = query.data?.filter((item) => item.case_type === direction.scenario) ?? [];
  return <><PageHeading title={t(direction.name)} copy={t(direction.description)} /><DirectionTabs direction={direction} />{query.isPending ? <Loading /> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : rows.length === 0 ? <Empty title={t("noCases")} description={t("noCasesCopy")} /> : <div className={styles.caseGrid}>{rows.map((item) => <article className={styles.caseCard} key={item.id}><h2>{item.person_name}</h2><p>{item.department ?? t("noDepartment")}</p><p>{t("eventDate")}: {new Intl.DateTimeFormat(i18n.language === "kk" ? "kk-KZ" : "ru-RU").format(new Date(item.event_date + "T12:00:00"))}</p><Link to={`/cases/${item.id}`}>{t("view")} →</Link></article>)}</div>}</>;
}
export function CaseDetail() {
  const { id } = useParams(); const { t } = useTranslation(); const query = useWorkspaceQuery<CaseRead>(`/cases/${encodeURIComponent(id!)}`);
  if (query.isPending) return <Loading />; if (query.error) return <Failure error={query.error} retry={() => { void query.refetch(); }} />;
  const item = query.data, direction = directions.find((value) => value.scenario === item.case_type)!;
  return <><Link className="back-link" to={`${direction.path}/cases`}>{t("backList")}</Link><PageHeading title={item.person_name} copy={`${t(direction.name)} · ${item.event_date}`} /><div className="panel stack"><h2>{t("caseContext")}</h2><p>{item.context ?? t("noContext")}</p><p>{t("department")}: {item.department ?? t("noDepartment")}</p><h2>{t("caseHistory")}</h2>{item.invitations.length === 0 ? <p>{t("noCaseHistory")}</p> : <ul>{item.invitations.map((invitation, index) => <li key={invitation.id}><Link to={`/surveys/${invitation.survey_id}/overview`}>{t("surveys")} · {index + 1}</Link></li>)}</ul>}</div></>;
}
export function Actions() { const { t } = useTranslation(); return <><PageHeading title={t("actions")} /><section className={styles.box}><Empty title={t("actionsEmpty")} description={t("actionsEmptyCopy")} to="/surveys?status=closed" action={t("goSurveys")} /></section></>; }
export function NotFound() { const { t } = useTranslation(); return <><PageHeading title={t("notFound")} /><Empty title="404" description={t("missingCopy")} to="/" action={t("goHome")} /></>; }
