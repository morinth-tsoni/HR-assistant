import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { useTranslation } from "react-i18next";
import type { Auth, Survey } from "../../api";
import { ApiError, request } from "../../api";
import { useSession, useWorkspaceQuery } from "../../app/session";
import { Failure, Loading, Status } from "../../shared/ui/States";
import type { Series } from "./types";
import { MetricValue } from "./OverviewUI";
import styles from "./Overview.module.css";

type RepeatCommand = { request_id: string; expected_revision: number; title: string };
export function SeriesPanel({ survey }: { survey: Survey }) {
 const { t, i18n } = useTranslation(), session = useSession(), client = useQueryClient(), navigate = useNavigate(); const owner = session.identity!.user.id, key = `repeat:${owner}:${survey.id}`;
 const saved = session.buffers.get(key) as { title?: string; command?: RepeatCommand } | undefined;
 const [title, setTitle] = useState(saved?.title ?? survey.title), [command, setCommand] = useState<RepeatCommand | undefined>(saved?.command);
 const query = useWorkspaceQuery<Series>(`/surveys/${survey.id}/series`, !!survey.series_id);
 useEffect(() => { session.buffers.set(key, { title, command }); }, [title, command, key, session.buffers]);
 const mutation = useMutation({ mutationFn: async () => {
   const auth = client.getQueryData<Auth | null>(["session"]);
   if (!auth || auth.user.id !== owner) throw new ApiError(401, "Authentication required");
   const body = command ?? { request_id: crypto.randomUUID(), expected_revision: survey.revision, title: title.trim() };
   session.buffers.set(key, { title, command: body }); setCommand(body);
   return request<Survey>(`/surveys/${survey.id}/repeat`, { method: "POST", csrf: auth.csrf_token, body });
 }, onSuccess: (created) => {
   if (client.getQueryData<Auth | null>(["session"])?.user.id !== owner) return;
   session.buffers.delete(key); void client.invalidateQueries({ queryKey: ["workspace", owner] }); navigate(`/surveys/${created.id}/questions`);
 }, onError: (error) => {
   if (client.getQueryData<Auth | null>(["session"])?.user.id !== owner) return;
   if (error instanceof ApiError && error.status >= 400 && error.status < 500 && ![401, 408, 429].includes(error.status)) { setCommand(undefined); session.buffers.set(key, { title }); }
 } });
 return <div className="stack"><section id="series-history" className="panel stack"><h2>{t("srHistory")}</h2><p>{t("srLimits")}</p>{!survey.series_id ? <p className="optional">{t("srNoSeries")}</p> : query.isPending ? <Loading /> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : <><p className="optional">{t("srAll")}</p><div className={styles.tableWrap} tabIndex={0} role="region" aria-label={t("srHistory")}><table className={styles.table}><thead><tr><th scope="col">{t("srWave")}</th><th scope="col">{t("srCompatibility")}</th><th scope="col">{t("ovResponses")}</th><th scope="col">{t("srScaleValues")}</th></tr></thead><tbody>{query.data.waves.map((wave) => <tr key={wave.id}><th scope="row"><Link aria-current={wave.id === survey.id ? "page" : undefined} to={`/surveys/${wave.id}/overview`}>{wave.title}</Link><small><Status status={wave.status} /></small>{wave.published_at && <small>{new Intl.DateTimeFormat(i18n.language === "kk" ? "kk-KZ" : "ru-RU", { dateStyle: "short", timeStyle: "short", timeZone: "UTC" }).format(new Date(wave.published_at))} UTC</small>}</th><td>{t(wave.comparison.core_matches ? "srCore" : "srChanged")}{!wave.comparison.context_matches && <small>{t("srContext")}</small>}<details><summary>{t("srDetails")}</summary>{wave.comparison.questions.map((item) => <div className={styles.change} key={item.question.id}>{i18n.language === "kk" ? item.question.text_kk : item.question.text_ru}<small>{t({ added: "srAdded", missing: "srMissing", changed: "srChangedQ", unchanged: "srUnchanged" }[item.state])}</small></div>)}</details></td><td>{wave.total_responses}{wave.case_count !== null && <small>{t("ovCases")}: {wave.case_count}</small>}{wave.status !== "draft" && <small><Link to={`/surveys/${wave.id}/results`}>{t("report")} →</Link></small>}</td><td>{wave.metrics.filter((m) => m.question.type === "scale").map((metric) => <p key={metric.question.id}>{i18n.language === "kk" ? metric.question.text_kk : metric.question.text_ru}<small>{t("ovMean")}: {metric.mean ?? "—"} · {t("ovValid")}: {metric.valid_count}</small><small>{t("srDelta")}: {metric.mean_delta === null ? "—" : `${metric.mean_delta > 0 ? "+" : ""}${metric.mean_delta}`}</small></p>)}{!wave.metrics.some((m) => m.question.type === "scale") && "—"}</td></tr>)}</tbody></table></div><div className={styles.history}>{query.data.waves.map((wave) => <details className="panel" key={wave.id}><summary>{wave.title} · {t("ovMetrics")}</summary>{wave.metrics.length ? <div className={styles.metricGrid}>{wave.metrics.map((metric) => <section className={styles.metric} key={metric.question.id}><h3>{i18n.language === "kk" ? metric.question.text_kk : metric.question.text_ru}</h3><MetricValue metric={metric} />{metric.question.type === "scale" && <p className="optional">{t("srDelta")}: {metric.mean_delta === null ? t("srNoDelta") : `${metric.mean_delta > 0 ? "+" : ""}${metric.mean_delta}`}</p>}</section>)}</div> : <p>{t("srNoMetrics")}</p>}</details>)}</div></> }</section>
 {survey.status === "closed" && ["onboarding", "pulse", "exit"].includes(survey.scenario) && <form className="panel stack" onSubmit={(event) => { event.preventDefault(); if (!mutation.isPending && (command || window.confirm(t("srConfirm")))) mutation.mutate(); }}><h2>{t("srRepeat")}</h2><p>{t("srCopy")}</p><label>{t("srTitle")}<input required minLength={3} maxLength={120} value={title} disabled={mutation.isPending || !!command || !session.auth} onChange={(event) => setTitle(event.target.value)} /></label>{mutation.error && <><Failure error={mutation.error} />{command && <p className="notice">{t("srUncertain")}</p>}</>}<div><button disabled={mutation.isPending || !session.auth}>{t(command ? "srRetry" : "srCreate")}</button></div></form>}
 </div>;
}

export function SeriesCheck({ survey }: { survey: Survey }) {
 const { t } = useTranslation(); const query = useWorkspaceQuery<Series>(`/surveys/${survey.id}/series`);
 useEffect(() => { void query.refetch(); }, [survey.revision, query.refetch]);
 const wave = query.data?.waves.find((w) => w.id === survey.id);
 return <aside className="notice stack">{query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : !wave || query.isFetching ? <Loading /> : <><strong>{t(wave.comparison.core_matches ? "srCore" : "srChanged")}</strong>{!wave.comparison.context_matches && <p>{t("srContext")}</p>}<p>{t("srLimits")}</p></>}<Link to={`/surveys/${survey.id}/overview`}>{t("srHistory")} →</Link></aside>;
}
