import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { ApiError, request } from "../api";
import type { Survey, Template } from "../api";
import { useSession, useWorkspaceQuery } from "../app/session";
import Editor from "../features/surveys/Editor";
import { directions, listPath } from "../features/surveys/directions";
import { choiceDraft, historical } from "../features/surveys/rules";
import Report from "../Report";
import { NavigationGuard } from "../shared/ui/NavigationGuard";
import { Empty, Failure, Loading, Status } from "../shared/ui/States";
import { PageHeading, useSurveyOperations } from "./Workspace";
import styles from "./Workspace.module.css";

type CreateInput = { title: string; scenario: string; objective: string; company_context: string };
export function NewSurvey() {
  const { t, i18n } = useTranslation(); const session = useSession(), client = useQueryClient(), navigate = useNavigate(); const [params] = useSearchParams();
  const templates = useWorkspaceQuery<Template[]>("/surveys/templates");
  const initial = { title: "", scenario: directions.some((item) => item.scenario === params.get("scenario")) ? params.get("scenario")! : "", objective: "", company_context: "" };
  const [form, setForm] = useState<CreateInput>(() => session.buffers.get("new-survey") as CreateInput ?? initial); const [error, setError] = useState("");
  const [createdId, setCreatedId] = useState<string | null>(null);
  const dirty = !!(form.title || form.objective || form.company_context || form.scenario !== initial.scenario);
  useEffect(() => { if (dirty) session.buffers.set("new-survey", form); else session.buffers.delete("new-survey"); }, [form, dirty, session.buffers]);
  const mutation = useMutation({ mutationFn: () => {
    if (!session.auth) throw new Error("Session is locked");
    return request<Survey>("/surveys", { method: "POST", csrf: session.auth.csrf_token, body: { ...form, title: form.title.trim(), objective: form.objective || null, company_context: form.company_context || null } });
  }, onSuccess: (survey) => { session.buffers.delete("new-survey"); client.setQueryData(["workspace", session.auth!.user.id, `/surveys/${survey.id}`], survey); void client.invalidateQueries({ queryKey: ["workspace", session.auth!.user.id, "/surveys"] }); setCreatedId(survey.id); } });
  useEffect(() => { if (createdId) navigate(`/surveys/${createdId}/questions`, { replace: true }); }, [createdId, navigate]);
  function submit(event: FormEvent) { event.preventDefault(); if (form.title.trim().length < 3) { setError(t("titleError")); return; } setError(""); mutation.mutate(); }
  const template = templates.data?.find((item) => item.scenario === form.scenario);
  function field(key: keyof CreateInput, value: string) { setForm((current) => ({ ...current, [key]: value })); }
  return <><NavigationGuard dirty={dirty && !createdId} onDiscard={() => session.buffers.delete("new-survey")} /><Link className="back-link" to={(directions.find((item) => item.scenario === form.scenario)?.path ?? "") + "/surveys"}>{t("backList")}</Link><PageHeading title={t("newSurvey")} copy={t("newSurveyCopy")} />
    {templates.isPending && <Loading />}{templates.error && <Failure error={templates.error} retry={() => { void templates.refetch(); }} />}
    <form className={`panel stack ${styles.form}`} onSubmit={submit}><fieldset className="stack editor-fields" disabled={mutation.isPending || !session.auth}>
      {error && <p role="alert" className="error">{error}</p>}{mutation.error && <Failure error={mutation.error} />}
      <label>{t("title")}<input autoComplete="off" required maxLength={120} value={form.title} onChange={(event) => field("title", event.target.value)} /></label>
      <label>{t("scenario")}<select aria-label={t("scenario")} required value={form.scenario} onChange={(event) => field("scenario", event.target.value)}><option value="">{t("chooseScenario")}</option>{templates.data?.map((item) => <option key={item.scenario} value={item.scenario}>{i18n.language === "kk" ? item.title_kk : item.title_ru}</option>)}</select></label>
      {template && <div className="template-info"><strong>{i18n.language === "kk" ? template.title_kk : template.title_ru}</strong><p>{i18n.language === "kk" ? template.description_kk : template.description_ru}</p><span>{t("questionCount", { count: template.questions.length })} · {t("translationReview")}</span></div>}
      <label>{t("objective")} <span className="optional">({t("optional")})</span><textarea maxLength={2000} value={form.objective} onChange={(event) => field("objective", event.target.value)} /></label>
      <label>{t("context")} <span className="optional">({t("optional")})</span><textarea maxLength={2000} value={form.company_context} onChange={(event) => field("company_context", event.target.value)} /></label>
      <div><button disabled={!templates.data?.length}>{t("createDraft")}</button></div>
    </fieldset></form></>;
}

type SurveyBuffer = { baseline: Survey; draft: Survey };
export function SurveyPage() {
  const { id, tab = "overview" } = useParams(); const { t } = useTranslation(); const session = useSession(), client = useQueryClient(), navigate = useNavigate();
  const key = `survey:${id}`; const buffer = session.buffers.get(key) as SurveyBuffer | undefined;
  const query = useWorkspaceQuery<Survey>(`/surveys/${encodeURIComponent(id!)}`);
  const [held, setHeld] = useState<Survey | null>(buffer?.baseline ?? null); const [initialDraft, setInitialDraft] = useState<Survey | null>(buffer?.draft ?? null);
  const [dirty, setDirty] = useState(!!buffer); const [reset, setReset] = useState(0); const [message, setMessage] = useState(""); const [error, setError] = useState(""); const [reportDirty, setReportDirty] = useState(false);
  const operations = useSurveyOperations();
  useEffect(() => { if (query.data && !held) { setHeld(query.data); setInitialDraft(query.data); } }, [query.data, held]);
  const changed = useCallback((draft: Survey) => {
    if (!held) return;
    const isDirty = JSON.stringify(draft) !== JSON.stringify(held); setDirty(isDirty);
    if (isDirty) session.buffers.set(key, { baseline: held, draft }); else session.buffers.delete(key);
  }, [held, key, session.buffers]);
  const reportChanged = useCallback((value: boolean) => { setReportDirty(value); if (value) session.buffers.set(`report:${id}`, true); else session.buffers.delete(`report:${id}`); }, [id, session.buffers]);
  const save = useMutation({ mutationFn: (draft: Survey) => {
    if (!session.auth) throw new Error("Session is locked");
    return request<Survey>(`/surveys/${id}`, { method: "PATCH", csrf: session.auth.csrf_token, body: { expected_revision: draft.revision, title: draft.title.trim(), objective: draft.objective, company_context: draft.company_context, questions: draft.questions } });
  }, onSuccess: (saved) => { session.buffers.delete(key); setDirty(false); setHeld(saved); setInitialDraft(saved); setReset((value) => value + 1); setMessage(t("saved")); client.setQueryData(["workspace", session.auth!.user.id, `/surveys/${id}`], saved); void client.invalidateQueries({ queryKey: ["workspace", session.auth!.user.id, "/surveys"] }); } });
  if (!held) return query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : <Loading />;
  const survey = tab === "questions" ? held : query.data ?? held;
  const destination = listPath(survey.scenario);
  if (!["overview", "questions", "collection", "results", "actions"].includes(tab)) return <Empty title={t("notFound")} description={t("missingCopy")} to={`/surveys/${id}/overview`} action={t("surveyOverview")} />;
  async function act(action: "publish" | "close" | "demo-responses", confirmation: string) {
    if (!window.confirm(t(confirmation))) return;
    try { await operations.mutateAsync({ survey, action }); if (action === "demo-responses") setMessage(t("generated", { count: 12 })); } catch { /* Render mutation error. */ }
  }
  async function reload() {
    if (dirty && !window.confirm(t("unsavedCopy"))) return;
    const result = await query.refetch();
    if (result.data) { session.buffers.delete(key); setDirty(false); setHeld(result.data); setInitialDraft(result.data); setReset((value) => value + 1); save.reset(); setMessage(""); }
  }
  return <><NavigationGuard dirty={dirty || reportDirty} onDiscard={() => { session.buffers.delete(key); session.buffers.delete(`report:${id}`); setDirty(false); setReportDirty(false); setInitialDraft(held); setReset((value) => value + 1); }} /><Link className="back-link" to={destination}>{t("backList")}</Link>
    <PageHeading title={survey.title} /><div className={styles.metadata}><Status status={survey.status} /><span>{t("questionCount", { count: survey.questions.length })}</span><span>{t("revision", { revision: survey.revision })}</span></div>
    <nav className={styles.tabs} aria-label={t("surveys")}>{[["overview", "surveyOverview"], ["questions", "questionTab"], ["collection", "collectionTab"], ["results", "resultsTab"], ["actions", "actions"]].map(([path, label]) => <NavLink key={path} to={`/surveys/${id}/${path}`}>{t(label)}</NavLink>)}</nav>
    {message && <p role="status" className="success-note">{message}</p>}{error && <p className="error" role="alert">{error}</p>}{operations.error && <Failure error={operations.error} />}
    {tab === "overview" && <section className="panel stack"><h2>{t("objective")}</h2><p>{survey.objective || t("noObjective")}</p><h2>{t("participation")}</h2><p>{t(survey.scenario === "exit" || choiceDraft(survey) ? "unavailableCollection" : "legacyCollection")}</p><div><Link className="button" to={`/surveys/${id}/${survey.status === "draft" ? "questions" : survey.status === "published" ? "collection" : "results"}`}>{t(survey.status === "draft" ? "edit" : survey.status === "published" ? "collectionTab" : "report")}</Link></div></section>}
    {tab === "questions" && <><div className="actions"><button className="secondary" disabled={query.isFetching || save.isPending} onClick={() => { void reload(); }}>{t("refresh")}</button></div>{save.error && (save.error instanceof ApiError && save.error.status === 409 ? <p className="error" role="alert">{t("saveConflict")}</p> : <Failure error={save.error} />)}<div lang="ru"><Editor key={`${id}:${reset}`} survey={initialDraft ?? survey} busy={save.isPending || !session.auth} onSave={(draft) => { setMessage(""); save.mutate(draft); }} onChange={changed} /></div></>}
    {tab === "collection" && <section className="panel stack"><h2>{t("collectionTab")}</h2>{survey.status === "draft" ? <><p>{t(survey.scenario === "exit" || choiceDraft(survey) || historical(survey) ? "blockedCollectionCopy" : "draftCollectionCopy")}</p><div><button disabled={operations.isPending || historical(survey) || choiceDraft(survey) || survey.scenario === "exit"} onClick={() => { void act("publish", "publishConfirm"); }}>{t("publish")}</button></div></> : survey.status === "closed" ? <Empty title={t("closed")} description={t("noSignals")} to={`/surveys/${id}/results`} action={t("report")} /> : <><p>{t("legacyCollection")}</p><label>{t("publicLink")}<input readOnly value={`${window.location.origin}/s/${survey.public_token}`} onFocus={(event) => event.target.select()} /></label><div className="actions"><button className="secondary" onClick={() => { setError(""); navigator.clipboard.writeText(`${window.location.origin}/s/${survey.public_token}`).then(() => setMessage(t("copied"))).catch(() => setError(t("copyError"))); }}>{t("copy")}</button><a className="button secondary" href={`/s/${survey.public_token}`} target="_blank" rel="noreferrer">{t("employeeForm")}</a>{session.identity?.demo_mode && <button className="secondary" disabled={operations.isPending} onClick={() => { void act("demo-responses", "generateConfirm"); }}>{t("generate")}</button>}<button disabled={operations.isPending} onClick={() => { void act("close", "closeConfirm"); }}>{t("closeCollection")}</button></div></>}</section>}
    {(tab === "results" || tab === "actions") && (survey.status !== "closed" ? <Empty title={t("noSignals")} description={t("draftCollectionCopy")} to={`/surveys/${id}/collection`} action={t("collectionTab")} /> : <div lang="ru"><Report key={`${id}:${tab}`} surveyId={survey.id} auth={session.identity!} onUnauthorized={() => { /* request() notifies the session provider. */ }} onBack={() => navigate(destination)} onDirtyChange={reportChanged} managedNavigation /></div>)}
  </>;
}
