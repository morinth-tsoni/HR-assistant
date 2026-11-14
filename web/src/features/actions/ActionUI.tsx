import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import "./i18n";
import "../ai/i18n";
import { useWorkspaceQuery } from "../../app/session";
import { Empty, Failure, Loading } from "../../shared/ui/States";
import type { ActionFields, ActionPage, ActionSource, HRAction } from "./types";
import { newActionPath, statusKey } from "./types";

export function actionTime(value: string, kk: boolean) { return new Intl.DateTimeFormat(kk ? "kk-KZ" : "ru-RU", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }).format(new Date(value)) + " UTC"; }
export function SourceCard({ source }: { source: ActionSource }) {
  const { t } = useTranslation(); return <section className="panel stack action-source"><h2>{t("acSource")}</h2><span className="badge">{t(source.source_kind === "response" ? "acResponse" : source.source_kind === "theme" ? "acTheme" : "acSurvey")}</span>{source.source_snapshot.ai_proposal && <p className="notice">{t("aiAction")} · {source.source_snapshot.ai_proposal.model}. {t("aiCopy")}</p>}<strong>{source.source_snapshot.survey_title}</strong>{source.source_snapshot.person_name && <p>{source.source_snapshot.person_name}</p>}{source.source_snapshot.theme_title && <p>{source.source_snapshot.theme_title} · {t("acVersion")} {source.source_snapshot.analysis_revision}</p>}<div><Link to={source.source_url}>{t("acOpenSource")} →</Link></div></section>;
}
export function FieldSummary({ value }: { value: ActionFields }) {
  const { t } = useTranslation(); return <div className="stack"><p className="source-value">{value.description}</p><p>{t("acStatus")}: {t(statusKey[value.status])} · {t("acOwner")}: {value.owner || t("acNoOwner")} · {t("acDue")}: {value.due_date || t("acNoDue")}</p>{value.expected_result && <p className="source-value">{t("acExpected")}: {value.expected_result}</p>}<p>{t("acEffect")}: {t(value.effect_state === "observed" ? "acObserved" : "acNotAssessed")}</p>{value.observed_result && <p className="source-value">{value.observed_result}</p>}{value.status === "cancelled" && <p className="source-value">{t("acCancelNote")}: {value.cancellation_note}</p>}</div>;
}
export function ActionRows({ rows }: { rows: HRAction[] }) {
  const { t } = useTranslation(); return <div className="stack">{rows.map((action) => <article className="panel stack action-card" key={action.id}><div className="section-heading"><h3><Link to={`/actions/${action.id}`}>{action.description}</Link></h3><div className="actions"><span className={`badge action-status-${action.status}`}>{t(statusKey[action.status])}</span>{action.overdue && <span className="badge action-overdue">{t("acOverdue")}</span>}</div></div><p>{t("acOwner")}: {action.owner || t("acNoOwner")} · {t("acDue")}: {action.due_date || t("acNoDue")}</p>{action.source_snapshot.person_name && <p>{action.source_snapshot.person_name}</p>}{action.source_snapshot.theme_title && <p>{action.source_snapshot.theme_title} · {t("acVersion")} {action.source_snapshot.analysis_revision}</p>}<p className="optional">{action.survey_title} · {t(action.effect_state === "observed" ? "acObserved" : "acNotAssessed")}</p><div className="actions"><Link to={`/actions/${action.id}`}>{t("acView")} →</Link><Link to={action.source_url}>{t("acOpenSource")} →</Link></div></article>)}</div>;
}
export function ActionSection({ surveyId, caseId, responseId, closed = false }: { surveyId?: string; caseId?: string; responseId?: string; closed?: boolean }) {
  const { t } = useTranslation(); const filters = new URLSearchParams({ ...(surveyId ? { survey_id: surveyId } : {}), ...(caseId ? { case_id: caseId } : {}), ...(responseId ? { response_id: responseId } : {}) });
  const query = useWorkspaceQuery<ActionPage>(`/actions?${filters}&limit=5`);
  return <section className="stack"><div className="section-heading"><h2>{t("acRelated")}</h2><div className="actions">{surveyId && !responseId && closed && <Link className="button secondary" to={newActionPath({ survey_id: surveyId, source_kind: "survey" })}>{t("acCreate")}</Link>}<Link to={`/actions?${filters}`}>{t("acViewAll")} →</Link></div></div>{query.isPending ? <Loading /> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : query.data.items.length ? <><p className="optional">{t("acCount", { count: query.data.total })}</p><ActionRows rows={query.data.items} /></> : <Empty title={t("acNone")} description={t("acNoneCopy")} />}</section>;
}
