import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import "./i18n";
import type { Auth, Question, Survey } from "../../api";
import { ApiError, request } from "../../api";
import { useSession } from "../../app/session";
import type { Analysis } from "../reports/types";
import { newActionPath } from "../actions/types";
import type { AICommand, AIJob, AIRef, AIStatus, AITheme, QuestionSuggestion } from "./types";
import { aiThemeId } from "./types";

const active = (job: { state: string }) => ["queued", "running", "retry_wait"].includes(job.state);
const stateKey = { queued: "aiQueued", running: "aiRunning", retry_wait: "aiRetryWait", succeeded: "aiSucceeded", failed: "aiFailed", stale: "aiStale" };

function useAIQuery<T>(path: string, enabled: boolean, poll = false) {
  const session = useSession();
  const query = useQuery<T>({ queryKey: ["workspace", session.identity?.user.id, path], queryFn: ({ signal }) => request<T>(path, { signal }), enabled: !!session.auth && enabled, refetchInterval: poll ? (state) => { const data = state.state.data; if (Array.isArray(data)) return data.some((item) => active(item as AIJob)) ? 2000 : 15000; if (data && typeof data === "object" && "state" in data) return active({ state: String(data.state) }) ? 2000 : false; return 15000; } : false });
  const [held, setHeld] = useState<{ path: string; data: T } | null>(null);
  useEffect(() => { if (query.data) setHeld({ path, data: query.data }); }, [path, query.data]);
  return { ...query, data: query.data ?? (held?.path === path ? held.data : undefined) };
}

function sourceValue(question: Question, value: unknown, kk: boolean) {
  if (question.type === "single_choice" || question.type === "multiple_choice") return (Array.isArray(value) ? value : [value]).map((id) => { const option = question.options?.find((row) => row.id === id); return option ? kk ? option.text_kk : option.text_ru : "—"; }).join("; ");
  return typeof value === "string" || typeof value === "number" ? String(value) : "—";
}

export function AIReferences({ refs, job }: { refs: AIRef[]; job: AIJob }) {
  const { t, i18n } = useTranslation(); const snapshot = job.snapshot as Analysis | undefined, kk = i18n.language === "kk";
  return <details className="ai-sources"><summary>{t("aiSource")}: {refs.length}</summary><ul className="stack">{refs.map((ref, index) => {
    const metric = snapshot?.questions.find((row) => "question" in row && row.question.id === ref.question_id), q = metric?.question;
    const answer = snapshot?.evidence?.find((row) => row.response_id === ref.response_id && row.question_id === ref.question_id);
    return <li key={`${ref.kind}:${ref.question_id}:${ref.response_id ?? index}`} className="source-value">{q ? <><strong>{kk ? q.text_kk : q.text_ru}</strong>{ref.kind === "metric" ? <p>{t("aiMetric")} · {t("aiSourceCount")}: {metric.valid_count} {metric.mean !== null && ` · ${t("anMean")}: ${metric.mean}`} {metric.choice_distribution?.map((item) => { const option = q.options?.find((row) => row.id === item.option_id); return <span key={item.option_id}> · {option ? kk ? option.text_kk : option.text_ru : item.option_id}: {item.count} ({item.percent}%)</span>; })}</p> : answer ? <><p>{answer.person_name ?? `${t("aiSubmission")} ${answer.ordinal}`} · <span lang={answer.language}>{sourceValue(q, answer.value, kk)}</span></p>{answer.case_id && <Link to={`/surveys/${job.survey_id}/responses/${answer.response_id}`}>{t("aiOriginalResponse")} →</Link>}</> : <p>{t("aiSourceUnavailable")}</p>}</> : t("aiSourceUnavailable")}</li>;
  })}</ul></details>;
}

type Props = {
  survey: Survey; kind: AIJob["kind"]; snapshot?: Analysis; currentQuestions?: Question[];
  beforeStart?: () => Promise<Survey | null>; disabled?: boolean;
  onQuestions?: (suggestions: QuestionSuggestion[], job: AIJob) => boolean;
  onSummary?: (text: string) => void; summary?: string;
  onTheme?: (theme: AITheme, id: string) => void; themeIds?: string[]; onGoToReview?: () => void;
};

export default function AIProposals({ survey, kind, snapshot, currentQuestions, beforeStart, disabled, onQuestions, onSummary, summary = "", onTheme, themeIds = [], onGoToReview }: Props) {
  const { t, i18n } = useTranslation(), session = useSession(), client = useQueryClient(); const [params, setParams] = useSearchParams();
  const owner = session.identity!.user.id, endpoint = `/surveys/${survey.id}/ai/jobs`, scope = `${owner}:${survey.id}:${kind}:${snapshot?.fingerprint ?? "draft"}`, bufferKey = `ai-command:${scope}`;
  const status = useAIQuery<AIStatus>("/ai/status", true, true);
  const list = useAIQuery<AIJob[]>(endpoint, !!status.data?.can_view_jobs, true);
  const jobs = list.data?.filter((job) => job.kind === kind) ?? [], pending = jobs.some(active);
  const chosen = params.get("ai_job") || jobs[0]?.id || "";
  const detail = useAIQuery<AIJob>(`/ai/jobs/${encodeURIComponent(chosen)}`, !!chosen && !!status.data?.can_view_jobs, true);
  const job = detail.data?.survey_id === survey.id && detail.data.kind === kind ? detail.data : undefined;
  useEffect(() => { if (job?.error_code === "quota_exhausted" || job?.error_code === "model_version_changed") void status.refetch(); }, [job?.error_code, status.refetch]);
  useEffect(() => { if (session.auth && status.data?.can_view_jobs && chosen) void detail.refetch(); }, [survey.revision, chosen, !!session.auth, status.data?.can_view_jobs, detail.refetch]);
  const [language, setLanguage] = useState<"ru" | "kk">(i18n.language === "kk" ? "kk" : "ru"), [selected, setSelected] = useState<string[]>([]);
  const [uncertain, setUncertain] = useState(() => !!(session.buffers.get(bufferKey) as { command?: AICommand } | undefined)?.command);
  useEffect(() => { setSelected([]); }, [job?.id]);
  const mutation = useMutation({ mutationFn: async () => {
    const saved = session.buffers.get(bufferKey) as { command?: AICommand } | undefined;
    let command = saved?.command;
    if (!command) {
      const current = beforeStart ? await beforeStart() : survey;
      if (!current) return null;
      command = { request_id: crypto.randomUUID(), kind, language, expected_revision: current.revision, ...(kind === "analysis" ? { source_fingerprint: snapshot!.fingerprint, date_from: snapshot!.period.date_from, date_to: snapshot!.period.date_to } : {}) };
    }
    const auth = client.getQueryData<Auth | null>(["session"]);
    if (!auth || auth.user.id !== owner) throw new ApiError(401, "Authentication required");
    session.buffers.set(bufferKey, { command, inFlight: true });
    try { return await request<AIJob>(endpoint, { method: "POST", csrf: auth.csrf_token, body: command }); }
    finally { const held = session.buffers.get(bufferKey) as { command?: AICommand } | undefined; if (held) session.buffers.set(bufferKey, { ...held, inFlight: false }); }
  }, onSuccess: (created) => {
    if (client.getQueryData<Auth | null>(["session"])?.user.id !== owner || !created) return;
    session.buffers.delete(bufferKey); setUncertain(false);
    client.setQueryData(["workspace", owner, `/ai/jobs/${created.id}`], created);
    void client.invalidateQueries({ queryKey: ["workspace", owner, endpoint] });
    setParams((old) => { const next = new URLSearchParams(old); next.set("ai_job", created.id); return next; }, { replace: true });
  }, onError: (error) => {
    const auth = client.getQueryData<Auth | null>(["session"]);
    if (auth && auth.user.id !== owner) return;
    const held = session.buffers.get(bufferKey) as { command?: AICommand } | undefined;
    const unknown = !!held?.command && (!(error instanceof ApiError) || error.status >= 500 || error.status === 401);
    setUncertain(unknown);
    if (!unknown) session.buffers.delete(bufferKey);
    void client.invalidateQueries({ queryKey: ["workspace", owner, endpoint] });
  } });
  const result = job?.result, hasCurrentPeriod = !snapshot || job?.source_fingerprint === snapshot.fingerprint;
  const canApply = !!session.auth && !disabled && job?.state === "succeeded" && job.source_current && hasCurrentPeriod;
  const unavailable = status.data?.reason === "quota_exhausted" ? "aiQuota" : status.data?.reason?.startsWith("qualification") ? "aiUnqualified" : "aiUnavailable";
  const summaryTooLong = summary.length + (result?.summary?.length ?? 0) + 2 > 10000;
  return <section className="panel stack ai-panel" aria-label={t("aiTitle")}><div><h3>{t("aiTitle")}</h3><p>{t("aiCopy")}</p></div>
    {status.data && !status.data.enabled && <p className="notice">{t(unavailable)}</p>}
    {(status.error || list.error || detail.error) && <p role="alert" className="error">{t("aiError")}</p>}
    {kind === "questions" && <p className="optional">{t(survey.objective?.trim() ? "aiSavedFirst" : "aiObjective")}</p>}
    <div className="actions"><label>{t("aiLanguage")}<select value={language} disabled={mutation.isPending || uncertain} onChange={(event) => setLanguage(event.target.value as "ru" | "kk")}><option value="ru">Русский</option><option value="kk">Қазақша</option></select></label><button type="button" disabled={!session.auth || mutation.isPending || !!disabled || status.data?.can_view_jobs && !list.data || !status.data?.enabled && !uncertain || pending && !uncertain || kind === "questions" && !survey.objective?.trim() && !uncertain} onClick={() => mutation.mutate()}>{t(mutation.isPending ? "aiSending" : uncertain ? "aiRetrySend" : jobs.length ? "aiRegenerate" : "aiGenerate")}</button>{status.data?.can_view_jobs && <button type="button" className="secondary" onClick={() => { void list.refetch(); if (chosen) void detail.refetch(); void status.refetch(); }}>{t("aiRefresh")}</button>}</div>
    <p className="optional">{t("aiChooseNew")}</p>{status.data?.enabled && !status.data.worker_recent && <p className="notice">{t("aiWorkerWait")}</p>}
    {mutation.error && <p role="alert" className="error">{t(uncertain ? "aiUncertain" : "aiError")}</p>}
    {(!status.data && status.isPending || status.data?.can_view_jobs && !list.data && !list.error || chosen && !detail.data && !detail.error) && <p role="status">{t("aiLoading")}</p>}
    {jobs.length > 0 && <label>{t("aiHistory")}<select value={chosen} onChange={(event) => setParams((old) => { const next = new URLSearchParams(old); next.set("ai_job", event.target.value); return next; })}>{!jobs.some((item) => item.id === chosen) && chosen && <option value={chosen}>{t("aiHistory")}</option>}{jobs.map((item) => <option key={item.id} value={item.id}>{new Date(item.created_at).toLocaleString(i18n.language === "kk" ? "kk-KZ" : "ru-RU", { timeZone: "UTC" })} UTC · {item.language.toUpperCase()} · {t(stateKey[item.state])}</option>)}</select></label>}
    {job && <><p role="status"><strong>{t(stateKey[job.state])}</strong> · {job.author} · {t("aiAttempts")}: {job.attempts} · {job.actual_model ?? job.requested_model}</p>{active(job) && <p>{t("aiWorkerWait")}</p>}{job.error_code && !active(job) && <p className="notice">{t(job.error_code === "quota_exhausted" ? "aiQuota" : job.state === "stale" ? "aiStaleCopy" : job.error_code === "invalid_result" ? "aiInvalidResult" : "aiGenerationError")}</p>}
      {kind === "analysis" && job.snapshot && "period" in job.snapshot && <p className="optional">{t("anPeriod")}: {job.snapshot.period.date_from || job.snapshot.period.date_to ? `${job.snapshot.period.date_from ?? "…"} — ${job.snapshot.period.date_to ?? "…"}` : t("anAll")} · UTC</p>}
      {result && (!job.source_current || !hasCurrentPeriod) && <p className="notice">{t(hasCurrentPeriod ? "aiStaleCopy" : "aiDifferentPeriod")} {!hasCurrentPeriod && kind === "analysis" && job.snapshot && "period" in job.snapshot && <button type="button" className="link-button" onClick={() => { const period = (job.snapshot as Analysis).period; setParams((old) => { const next = new URLSearchParams(old); next.delete("version"); if (period.date_from) next.set("from", period.date_from); else next.delete("from"); if (period.date_to) next.set("to", period.date_to); else next.delete("to"); return next; }); }}>{t("aiRestorePeriod")}</button>}</p>}
      {result?.suggestions && <><div className="stack">{!result.suggestions.length && <p>{t("aiNoChanges")}</p>}{result.suggestions.map((item) => { const current = currentQuestions?.find((q) => q.id === item.question_id); return <article key={item.question_id} className="ai-proposal stack"><label className="checkbox"><input type="checkbox" checked={selected.includes(item.question_id)} disabled={!canApply || !current} onChange={(event) => setSelected((old) => event.target.checked ? [...old, item.question_id] : old.filter((id) => id !== item.question_id))} />{t("aiSelect")}</label><div className="ai-comparison"><div><strong>{t("aiQuestionCurrent")}</strong><p>{current?.text_ru}</p><p lang="kk">{current?.text_kk}</p><ul>{current?.options?.map((option) => <li key={option.id}>{option.text_ru} / {option.text_kk}</li>)}</ul></div><div><strong>{t("aiQuestionProposed")}</strong><p>{item.text_ru}</p><p lang="kk">{item.text_kk}</p><ul>{item.options.map((option) => <li key={option.id}>{option.text_ru} / {option.text_kk}</li>)}</ul></div></div><p lang={job.language}><strong>{t("aiReason")}:</strong> {item.reason}</p></article>; })}</div><div><button type="button" disabled={!canApply || !selected.length} onClick={() => { if (window.confirm(t("aiConfirmQuestions"))) { if (onQuestions?.(result.suggestions!.filter((item) => selected.includes(item.question_id)), job) !== false) setSelected([]); } }}>{t("aiApplyQuestions")}</button></div></>}
      {result?.summary !== undefined && <><p className="notice">{t("aiObservationFacts")}</p><article className="ai-proposal stack"><h4>{t("aiSummary")}</h4><p className="source-value" lang={job.language}>{result.summary}</p><AIReferences refs={result.summary_sources ?? []} job={job} /><div><button type="button" disabled={!canApply || summaryTooLong || summary.includes(result.summary)} onClick={() => onSummary?.(result.summary!)}>{t(summary.includes(result.summary) ? "aiAdded" : "aiAddSummary")}</button></div>{summaryTooLong && <p className="notice">{t("aiSummaryLimit")}</p>}</article>{result.themes?.map((theme, index) => <article className="ai-proposal stack" key={index}><span className="badge">{t("aiHypothesis")}</span><h4>{theme.title}</h4><p className="source-value" lang={job.language}>{theme.interpretation}</p><AIReferences refs={theme.sources} job={job} /><div><button type="button" disabled={!canApply || themeIds.includes(aiThemeId(job, index)) || themeIds.length >= 20} onClick={() => onTheme?.(theme, aiThemeId(job, index))}>{t(themeIds.includes(aiThemeId(job, index)) ? "aiAdded" : "aiAddTheme")}</button></div></article>)}{result.suggested_actions?.map((action, index) => <article className="ai-proposal stack" key={index}><h4>{t("aiAction")}</h4><p lang={job.language}>{action.description}</p><p>{t("aiExpected")}: {action.expected_result}</p><AIReferences refs={action.sources} job={job} />{canApply && <div><Link className="button secondary" to={newActionPath({ survey_id: survey.id, source_kind: "survey", ai_job_id: job.id, ai_action_index: index })}>{t("aiCreateAction")} →</Link></div>}</article>)}<p className="optional">{t("aiReviewRequired")}</p>{onGoToReview && <div><button type="button" className="secondary" onClick={onGoToReview}>{t("aiGoToReview")} →</button></div>}</>}
      {result?.limitations && <aside className="notice"><strong>{t("aiLimitations")}</strong><ul>{result.limitations.map((text, index) => <li lang={job.language} key={index}>{text}</li>)}</ul></aside>}
    </>}
  </section>;
}
