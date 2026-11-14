import { Link, useParams } from "react-router";
import { useTranslation } from "react-i18next";
import "../features/surveys/collection-i18n";
import type { NamedResponse, Question, Survey } from "../api";
import { useWorkspaceQuery } from "../app/session";
import { Empty, Failure, Loading } from "../shared/ui/States";
import { ActionSection } from "../features/actions/ActionUI";
import { newActionPath } from "../features/actions/types";
import { PageHeading } from "./Workspace";

export function NamedResponseList({ survey }: { survey: Survey }) {
  const { t } = useTranslation(); const query = useWorkspaceQuery<NamedResponse[]>(`/surveys/${survey.id}/responses`);
  return <div className="stack"><h2>{t("collectResponses")}</h2>{query.isPending ? <Loading /> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : !query.data.length ? <Empty title={t("collectNoResponses")} description={t("collectNoResponsesCopy")} /> : query.data.map((response) => <article key={response.id} className="panel stack"><h3>{response.person_name}</h3><p>{t("collectCompleted")}</p><div><Link className="button" to={`/surveys/${survey.id}/responses/${response.id}`}>{t("collectViewResponse")}</Link></div></article>)}</div>;
}
function Answer({ question, value }: { question: Question; value: NamedResponse["answers"][string] | undefined }) {
  const { t, i18n } = useTranslation();
  if (value === undefined || value === null) return <p className="optional">{t("collectNotAnswered")}</p>;
  if (question.type === "text") return <blockquote>{String(value)}</blockquote>;
  if (question.type === "scale") return <strong>{String(value)} · {question.scale_min}–{question.scale_max}</strong>;
  const ids = Array.isArray(value) ? value : [value];
  return <ul>{ids.map((id) => { const option = question.options?.find((item) => item.id === id); return <li key={String(id)}>{option ? i18n.language === "kk" ? option.text_kk : option.text_ru : t("collectUnknown")}</li>; })}</ul>;
}
export function NamedResponsePage() {
  const { id, responseId } = useParams(); const { t, i18n } = useTranslation(); const query = useWorkspaceQuery<NamedResponse>(`/surveys/${encodeURIComponent(id!)}/responses/${encodeURIComponent(responseId!)}`);
  if (query.isPending) return <Loading />; if (query.error) return <Failure error={query.error} retry={() => { void query.refetch(); }} />;
  const response = query.data;
  return <><Link className="back-link" to={`/surveys/${id}/collection`}>{t("backList")}</Link><PageHeading title={t("collectResponseHeading")} copy={response.survey_title} /><div className="actions" style={{ marginBottom: 20 }}><Link className="button" to={newActionPath({ survey_id: response.survey_id, source_kind: "response", response_id: response.id })}>{t("acCreate")}</Link></div><section className="panel stack response-summary"><h2>{response.person_name}</h2><p>{t("collectSubmitted")}: {new Intl.DateTimeFormat(i18n.language === "kk" ? "kk-KZ" : "ru-RU", { dateStyle: "medium", timeStyle: "short" }).format(new Date(response.submitted_at))}</p><p>{t("collectImmediate")}</p><Link to={`/cases/${response.case_id}`}>{t("cases")} →</Link></section><div className="stack" style={{ marginTop: 24 }}>{response.questions.map((question, index) => <article className="panel stack answer-card" key={question.id}><h3>{index + 1}. {i18n.language === "kk" ? question.text_kk : question.text_ru}</h3><Answer question={question} value={response.answers[question.id]} /></article>)}</div><div style={{ marginTop: 24 }}><ActionSection surveyId={response.survey_id} responseId={response.id} /></div></>;
}
