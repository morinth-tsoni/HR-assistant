import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import "./collection-i18n";
import { ApiError, request } from "../../api";
import type { CaseRead, CollectionState, Invitation, Survey } from "../../api";
import { useSession, useWorkspaceQuery } from "../../app/session";
import { Empty, Failure, Loading } from "../../shared/ui/States";
import { personal, legacyReport } from "./collection-policy";
import { historical } from "./rules";
import { useSurveyOperations } from "../../pages/Workspace";

const statusKey = { pending: "collectPending", issued: "collectIssued", completed: "collectCompleted", expired: "collectExpired", revoked: "collectRevoked", closed: "collectClosed" };

function InvitationRow({ invitation, survey, days }: { invitation: Invitation; survey: Survey; days: number }) {
  const { t, i18n } = useTranslation();
  const session = useSession();
  const client = useQueryClient();
  const [raw, setRaw] = useState<{ path: string; revision: number } | null>(null);
  const [message, setMessage] = useState("");

  const mutation = useMutation({
    gcTime: 0,
    mutationFn: async (action: "issue" | "revoke") => {
      if (!session.auth) throw new ApiError(401, "Authentication required");
      const result = await request<{ invitation?: Invitation; path?: string }>(`/surveys/${survey.id}/invitations/${invitation.id}/${action}`, {
        method: "POST",
        csrf: session.auth.csrf_token,
        body: { expected_revision: invitation.link_revision, ...(action === "issue" ? { expires_in_days: days } : {}) },
      });
      if (client.getQueryData<{ user: { id: string } } | null>(["session"])?.user.id !== session.identity?.user.id) return;
      if (result.path && result.invitation) setRaw({ path: result.path, revision: result.invitation.link_revision });
      else setRaw(null);
    },
    onSuccess: () => {
      setMessage("");
      void client.invalidateQueries({ queryKey: ["workspace"] });
    },
  });

  const path = raw && raw.revision === invitation.link_revision && invitation.status === "issued" && survey.status === "published" ? `${window.location.origin}${raw.path}` : null;

  return (
    <article className="panel stack invitation-card">
      <div className="section-heading">
        <div>
          <h3>{invitation.person_name}</h3>
          <span className="badge">{t(statusKey[invitation.status])}</span>
        </div>
        <Link to={`/cases/${invitation.case_id}`}>{t("cases")} →</Link>
      </div>
      {invitation.expires_at && (
        <p className="optional">
          {t("collectUntil")}: {new Intl.DateTimeFormat(i18n.language === "kk" ? "kk-KZ" : "ru-RU", { dateStyle: "medium" }).format(new Date(invitation.expires_at))}
        </p>
      )}
      {invitation.response_id && (
        <div>
          <Link className="button" to={`/surveys/${survey.id}/responses/${invitation.response_id}`}>{t("collectViewResponse")}</Link>
        </div>
      )}
      {path && (
        <div className="stack">
          <label>{t("publicLink")}<input readOnly value={path} onFocus={(event) => event.target.select()} /></label>
          <div className="actions">
            <button onClick={() => { navigator.clipboard.writeText(path).then(() => setMessage(t("copied"))).catch(() => setMessage(t("copyError"))); }}>{t("copy")}</button>
            <a className="button secondary" href={raw!.path} target="_blank" rel="noreferrer">{t("employeeForm")} ↗</a>
          </div>
        </div>
      )}
      {message && <p role="status">{message}</p>}
      {mutation.error && <p role="alert" className="error">{t(mutation.error instanceof ApiError && mutation.error.status === 409 ? "collectChanged" : "collectMutationError")}</p>}
      {survey.status === "published" && !invitation.completed_at && (
        <div className="actions">
          <button disabled={mutation.isPending || !Number.isInteger(days) || days < 1 || days > 30} onClick={() => { if (window.confirm(t("collectIssueConfirm"))) mutation.mutate("issue"); }}>
            {t(invitation.issued ? "collectReissue" : "collectIssue")}
          </button>
          {invitation.issued && !invitation.revoked_at && (
            <button className="danger" disabled={mutation.isPending} onClick={() => { if (window.confirm(t("collectRevokeConfirm"))) mutation.mutate("revoke"); }}>
              {t("collectRevoke")}
            </button>
          )}
        </div>
      )}
    </article>
  );
}

export default function Collection({ survey }: { survey: Survey }) {
  const { t, i18n } = useTranslation();
  const session = useSession();
  const client = useQueryClient();
  const named = personal(survey);
  const state = useWorkspaceQuery<CollectionState>(`/surveys/${survey.id}/collection`);
  const cases = useWorkspaceQuery<CaseRead[]>("/cases", named);
  const [caseId, setCaseId] = useState("");
  const [days, setDays] = useState(7);
  const [message, setMessage] = useState("");
  const operations = useSurveyOperations();

  const attach = useMutation({
    mutationFn: () => {
      if (!session.auth) throw new ApiError(401, "Authentication required");
      return request(`/cases/${caseId}/surveys/${survey.id}`, { method: "PUT", csrf: session.auth.csrf_token });
    },
    onSuccess: () => {
      setCaseId("");
      void client.invalidateQueries({ queryKey: ["workspace"] });
    },
  });

  const candidates = cases.data?.filter((item) => item.case_type === survey.scenario && !state.data?.invitations.some((invitation) => invitation.case_id === item.id)) ?? [];

  async function action(value: "publish" | "close" | "demo-responses", prompt: string) {
    if (!window.confirm(t(prompt))) return;
    try {
      await operations.mutateAsync({ survey, action: value });
      if (value === "demo-responses") setMessage(t("generated", { count: 12 }));
    } catch { /* Render error. */ }
  }

  return (
    <div className="stack">
      <section className="panel stack collection-summary">
        <div className="section-heading">
          <div>
            <h2>{t(named ? "collectPersonal" : "collectCommon")}</h2>
            <p>{t(named ? "collectNamedCopy" : "collectCommonCopy")}</p>
          </div>
        </div>
        {state.data && <strong style={{ fontSize: "1.05rem" }}>{t("collectCount", { count: state.data.response_count })}</strong>}
        {state.isPending && <Loading />}
        {state.error && <Failure error={state.error} retry={() => { void state.refetch(); }} />}
        {operations.error && <p role="alert" className="error">{t("collectChanged")}</p>}
        {message && <p role="status">{message}</p>}

        {!named && survey.status === "published" && (
          <div style={{ background: "var(--primary-soft)", border: "1px solid var(--line)", borderRadius: "12px", padding: "16px", display: "flex", flexDirection: "column", gap: "10px" }}>
            <label>
              <strong>{t("publicLink")}</strong>
              <input readOnly value={`${window.location.origin}/s/${survey.public_token}`} onFocus={(event) => event.target.select()} />
            </label>
            <div className="actions">
              <button onClick={() => { navigator.clipboard.writeText(`${window.location.origin}/s/${survey.public_token}`).then(() => setMessage(t("copied"))).catch(() => setMessage(t("copyError"))); }}>
                {t("copy")}
              </button>
              <a className="button secondary" href={`/s/${survey.public_token}`} target="_blank" rel="noreferrer">{t("employeeForm")} ↗</a>
            </div>
          </div>
        )}

        {survey.status === "draft" && (
          <>
            <p>{t(named ? "collectPublishFirst" : "draftCollectionCopy")}</p>
            <div>
              <button disabled={operations.isPending || historical(survey) || (named && !state.data?.invitations.length)} onClick={() => { void action("publish", "publishConfirm"); }}>
                {t("publish")}
              </button>
            </div>
          </>
        )}

        {survey.status === "published" && (
          <div className="actions">
            {session.identity?.demo_mode && legacyReport(survey) && (
              <button className="secondary" disabled={operations.isPending} onClick={() => { void action("demo-responses", "generateConfirm"); }}>
                {t("generate")}
              </button>
            )}
            <button className="secondary" disabled={operations.isPending} onClick={() => { void action("close", "closeConfirm"); }}>
              {t("closeCollection")}
            </button>
          </div>
        )}

        {survey.participation_notice && (
          <details>
            <summary style={{ cursor: "pointer", fontSize: "0.82rem", color: "var(--muted)" }}>
              {i18n.language === "kk" ? "Қызметкер сауалнама алдында не көреді" : "Что увидит сотрудник перед началом опроса"}
            </summary>
            <p className="privacy-copy" style={{ marginTop: "8px" }}>
              {survey.participation_notice[i18n.language === "kk" ? "notice_kk" : "notice_ru"]}
            </p>
          </details>
        )}
      </section>

      {named && (
        <>
          <h2>{t("collectCases")}</h2>
          {survey.status !== "closed" && (
            <section className="panel stack">
              {cases.error && <Failure error={cases.error} retry={() => { void cases.refetch(); }} />}
              <div className="actions">
                <Link className="button secondary" to={`/cases/new?scenario=${survey.scenario}`}>{t("collectNewCase")}</Link>
              </div>
              {candidates.length ? (
                <form className="stack" onSubmit={(event) => { event.preventDefault(); if (caseId && !attach.isPending) attach.mutate(); }}>
                  <label>
                    {t("collectChoose")}
                    <select required aria-label={t("collectChoose")} value={caseId} onChange={(event) => setCaseId(event.target.value)}>
                      <option value="">{t("collectChoose")}</option>
                      {candidates.map((item) => <option key={item.id} value={item.id}>{item.person_name} · {item.event_date}</option>)}
                    </select>
                  </label>
                  <div><button disabled={attach.isPending || !caseId}>{t("collectAttach")}</button></div>
                </form>
              ) : (
                !cases.isPending && !state.data?.invitations.length && <Empty title={t("collectNone")} description={t("collectNoneCopy")} />
              )}
              {attach.error && <p className="error" role="alert">{t("collectChanged")}</p>}
              {survey.status === "published" && (
                <label className="expiry-field">
                  {t("collectExpiry")}
                  <input type="number" min={1} max={30} step={1} value={days || ""} onChange={(event) => setDays(Number(event.target.value))} />
                </label>
              )}
            </section>
          )}
          {state.data?.invitations.map((invitation) => (
            <InvitationRow key={invitation.id} invitation={invitation} survey={survey} days={days} />
          ))}
        </>
      )}

      {survey.status !== "draft" && (
        <div>
          <Link className="button" to={`/surveys/${survey.id}/results`}>{t("report")} →</Link>
        </div>
      )}
    </div>
  );
}