import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { request } from "../api";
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

type CreateInput = { title: string; scenario: string; template_id: string; objective: string; company_context: string };
export function NewSurvey() {
  const { t, i18n } = useTranslation(); const session = useSession(), client = useQueryClient(), navigate = useNavigate(); const [params] = useSearchParams();
  const templates = useWorkspaceQuery<Template[]>("/surveys/templates");
  const initial = { title: "", template_id: "", scenario: directions.some((item) => item.scenario === params.get("scenario")) ? params.get("scenario")! : "", objective: "", company_context: "" };
  const [form, setForm] = useState<CreateInput>(() => session.buffers.get("new-survey") as CreateInput ?? initial); const [error, setError] = useState("");
  const [createdId, setCreatedId] = useState<string | null>(null);
  const dirty = !!(form.title || form.objective || form.company_context || form.scenario !== initial.scenario || form.template_id);
  useEffect(() => { if (dirty) session.buffers.set("new-survey", form); else session.buffers.delete("new-survey"); }, [form, dirty, session.buffers]);
  const mutation = useMutation({ mutationFn: () => {
    if (!session.auth) throw new Error("Session is locked");
    return request<Survey>("/surveys", { method: "POST", csrf: session.auth.csrf_token, body: { ...form, title: form.title.trim(), objective: form.objective || null, company_context: form.company_context || null } });
  }, onSuccess: (survey) => { session.buffers.delete("new-survey"); client.setQueryData(["workspace", session.auth!.user.id, `/surveys/${survey.id}`], survey); void client.invalidateQueries({ queryKey: ["workspace", session.auth!.user.id, "/surveys"] }); setCreatedId(survey.id); } });
  useEffect(() => { if (createdId) navigate(`/surveys/${createdId}/questions`, { replace: true }); }, [createdId, navigate]);
  function submit(event: FormEvent) { event.preventDefault(); if (!form.template_id) { setError(t("editorTemplateError")); return; } if (form.title.trim().length < 3) { setError(t("titleError")); return; } setError(""); mutation.mutate(); }
  const template = templates.data?.find((item) => item.id === form.template_id);
  function field(key: keyof CreateInput, value: string) { setForm((current) => ({ ...current, [key]: value })); }
  return <><NavigationGuard dirty={dirty && !createdId} onDiscard={() => session.buffers.delete("new-survey")} /><Link className="back-link" to={(directions.find((item) => item.scenario === form.scenario)?.path ?? "") + "/surveys"}>{t("backList")}</Link><PageHeading title={t("newSurvey")} copy={t("newSurveyCopy")} />
    {templates.isPending && <Loading />}{templates.error && <Failure error={templates.error} retry={() => { void templates.refetch(); }} />}
    <form className={`panel stack ${styles.form}`} onSubmit={submit}><fieldset className="stack editor-fields" disabled={mutation.isPending || !session.auth}>
      {error && <p role="alert" className="error">{error}</p>}{mutation.error && <Failure error={mutation.error} />}
      <label>{t("title")}<input autoComplete="off" required maxLength={120} value={form.title} onChange={(event) => field("title", event.target.value)} /></label>
      <label>{t("scenario")}<select aria-label={t("scenario")} required value={form.scenario} onChange={(event) => { const scenario = event.target.value; setForm((current) => { const previous = templates.data?.find((base) => base.id === current.template_id); const generatedGoal = current.objective === previous?.description_ru || current.objective === previous?.description_kk; return { ...current, scenario, template_id: "", objective: generatedGoal ? "" : current.objective }; }); }}><option value="">{t("chooseScenario")}</option>{directions.map((item) => <option key={item.scenario} value={item.scenario}>{t(item.name)}</option>)}</select></label>
      <fieldset className="stack template-choices"><legend>{t("editorTemplate")}</legend><p className="optional">{t("editorTemplateCopy")}</p>{!form.scenario && <p>{t("chooseScenario")}</p>}{templates.data?.filter((item) => item.scenario === form.scenario).map((item) => <label className={`template-choice ${form.template_id === item.id ? "selected" : ""}`} key={item.id}><input type="radio" name="template" required checked={form.template_id === item.id} onChange={() => setForm((current) => { const previous = templates.data?.find((base) => base.id === current.template_id); const generatedGoal = !current.objective.trim() || current.objective === previous?.description_ru || current.objective === previous?.description_kk; return { ...current, template_id: item.id!, objective: generatedGoal ? i18n.language === "kk" ? item.description_kk : item.description_ru : current.objective }; })} /><span><strong>{i18n.language === "kk" ? item.title_kk : item.title_ru}</strong><span>{i18n.language === "kk" ? item.description_kk : item.description_ru}</span></span></label>)}</fieldset>
      {template && <div className="template-info"><span>{t("questionCount", { count: template.questions.length })} · {t("translationReview")}</span></div>}
      <label>{t("objective")} <span className="optional">({t("optional")})</span><textarea maxLength={2000} value={form.objective} onChange={(event) => field("objective", event.target.value)} /></label>
      <label>{t("context")} <span className="optional">({t("optional")})</span><textarea maxLength={2000} value={form.company_context} onChange={(event) => field("company_context", event.target.value)} /></label>
      <div><button disabled={!templates.data?.length}>{t("createDraft")}</button></div>
    </fieldset></form></>;
}

export function SurveyPage() {
  const { id, tab = "overview" } = useParams(); const { t } = useTranslation(); const session = useSession(), navigate = useNavigate();
  const query = useWorkspaceQuery<Survey>(`/surveys/${encodeURIComponent(id!)}`);
  const [held, setHeld] = useState<Survey | null>(null); const [message, setMessage] = useState(""); const [error, setError] = useState(""); const [reportDirty, setReportDirty] = useState(false);
  const operations = useSurveyOperations();
  useEffect(() => { if (query.data) setHeld(query.data); }, [query.data]);
  const reportChanged = useCallback((value: boolean) => { setReportDirty(value); if (value) session.buffers.set(`report:${id}`, true); else session.buffers.delete(`report:${id}`); }, [id, session.buffers]);
  if (!held) return query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : <Loading />;
  const survey = query.data ?? held;
  const destination = listPath(survey.scenario);
  if (!["overview", "questions", "collection", "results", "actions"].includes(tab)) return <Empty title={t("notFound")} description={t("missingCopy")} to={`/surveys/${id}/overview`} action={t("surveyOverview")} />;
  async function act(action: "publish" | "close" | "demo-responses", confirmation: string) {
    if (!window.confirm(t(confirmation))) return;
    try { await operations.mutateAsync({ survey, action }); if (action === "demo-responses") setMessage(t("generated", { count: 12 })); } catch { /* Render mutation error. */ }
  }
  return <>{tab !== "questions" && <NavigationGuard dirty={reportDirty} onDiscard={() => { session.buffers.delete(`report:${id}`); setReportDirty(false); }} />}<Link className="back-link" to={destination}>{t("backList")}</Link>
    <PageHeading title={survey.title} /><div className={styles.metadata}><Status status={survey.status} /><span>{t("questionCount", { count: survey.questions.length })}</span><span>{t("revision", { revision: survey.revision })}</span></div>
    <nav className={styles.tabs} aria-label={t("surveys")}>{[["overview", "surveyOverview"], ["questions", "questionTab"], ["collection", "collectionTab"], ["results", "resultsTab"], ["actions", "actions"]].map(([path, label]) => <NavLink key={path} to={`/surveys/${id}/${path}`}>{t(label)}</NavLink>)}</nav>
    {message && <p role="status" className="success-note">{message}</p>}{error && <p className="error" role="alert">{error}</p>}{operations.error && <Failure error={operations.error} />}
    {tab === "overview" && <section className="panel stack"><h2>{t("objective")}</h2><p>{survey.objective || t("noObjective")}</p><h2>{t("participation")}</h2><p>{t(survey.scenario === "exit" || choiceDraft(survey) ? "unavailableCollection" : "legacyCollection")}</p><div><Link className="button" to={`/surveys/${id}/${survey.status === "draft" ? "questions" : survey.status === "published" ? "collection" : "results"}`}>{t(survey.status === "draft" ? "edit" : survey.status === "published" ? "collectionTab" : "report")}</Link></div></section>}
    {tab === "questions" && <Editor survey={held} latest={query.data} />}
    {tab === "collection" && <section className="panel stack"><h2>{t("collectionTab")}</h2>{survey.status === "draft" ? <><p>{t(survey.scenario === "exit" || choiceDraft(survey) || historical(survey) ? "blockedCollectionCopy" : "draftCollectionCopy")}</p><div><button disabled={operations.isPending || historical(survey) || choiceDraft(survey) || survey.scenario === "exit"} onClick={() => { void act("publish", "publishConfirm"); }}>{t("publish")}</button></div></> : survey.status === "closed" ? <Empty title={t("closed")} description={t("noSignals")} to={`/surveys/${id}/results`} action={t("report")} /> : <><p>{t("legacyCollection")}</p><label>{t("publicLink")}<input readOnly value={`${window.location.origin}/s/${survey.public_token}`} onFocus={(event) => event.target.select()} /></label><div className="actions"><button className="secondary" onClick={() => { setError(""); navigator.clipboard.writeText(`${window.location.origin}/s/${survey.public_token}`).then(() => setMessage(t("copied"))).catch(() => setError(t("copyError"))); }}>{t("copy")}</button><a className="button secondary" href={`/s/${survey.public_token}`} target="_blank" rel="noreferrer">{t("employeeForm")}</a>{session.identity?.demo_mode && <button className="secondary" disabled={operations.isPending} onClick={() => { void act("demo-responses", "generateConfirm"); }}>{t("generate")}</button>}<button disabled={operations.isPending} onClick={() => { void act("close", "closeConfirm"); }}>{t("closeCollection")}</button></div></>}</section>}
    {(tab === "results" || tab === "actions") && (survey.status !== "closed" ? <Empty title={t("noSignals")} description={t("draftCollectionCopy")} to={`/surveys/${id}/collection`} action={t("collectionTab")} /> : <div lang="ru"><Report key={`${id}:${tab}`} surveyId={survey.id} auth={session.identity!} onUnauthorized={() => { /* request() notifies the session provider. */ }} onBack={() => navigate(destination)} onDirtyChange={reportChanged} managedNavigation /></div>)}
  </>;
}
