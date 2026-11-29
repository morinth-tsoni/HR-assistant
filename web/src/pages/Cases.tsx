import { useEffect, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import "../features/surveys/collection-i18n";
import { ApiError, request } from "../api";
import type { Auth, CaseRead } from "../api";
import { useSession, useWorkspaceQuery } from "../app/session";
import type { Direction } from "../features/surveys/directions";
import { directions } from "../features/surveys/directions";
import { Empty, Failure, Loading } from "../shared/ui/States";
import { NavigationGuard } from "../shared/ui/NavigationGuard";
import { ActionSection } from "../features/actions/ActionUI";
import { PageHeading, DirectionTabs } from "./Workspace";
import { SyncedEmployeeList } from "./DirectionEmployees";
import styles from "./Workspace.module.css";

const caseSchema = z.object({ case_type: z.enum(["onboarding", "exit"]), person_name: z.string().trim().min(1).max(120), event_date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/), department: z.string().max(120), context: z.string().max(2000), responsible_hr_id: z.string(), synthetic_acknowledged: z.boolean().refine(Boolean) });
type CaseInput = z.infer<typeof caseSchema>;
export function Cases({ direction }: { direction: Direction }) {
  const { t, i18n } = useTranslation();
  const query = useWorkspaceQuery<CaseRead[]>("/cases");
  const rows = query.data?.filter((item) => item.case_type === direction.scenario) ?? [];
  return (
    <>
      <PageHeading title={t(direction.name)} copy={t(direction.description)} />
      <DirectionTabs direction={direction} />
      <SyncedEmployeeList direction={direction} />
      <div className="actions" style={{ marginBottom: 24 }}>
        <Link className="button" to={`/cases/new?scenario=${direction.scenario}`}>{t("collectNewCase")}</Link>
      </div>
      {query.isPending ? <Loading /> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : rows.length === 0 ? <Empty title={t("noCases")} description={t("caseCreateCopy")} /> : (
        <div className={styles.caseGrid}>
          {rows.map((item) => (
            <article className={styles.caseCard} key={item.id}>
              <h2>{item.person_name}</h2>
              <p>{item.department ?? t("noDepartment")}</p>
              <p>{t("eventDate")}: {new Intl.DateTimeFormat(i18n.language === "kk" ? "kk-KZ" : "ru-RU").format(new Date(item.event_date + "T12:00:00"))}</p>
              <Link to={`/cases/${item.id}`}>{t("view")} →</Link>
            </article>
          ))}
        </div>
      )}
    </>
  );
}
export function CaseDetail() {
  const { id } = useParams(); const { t } = useTranslation(); const query = useWorkspaceQuery<CaseRead>(`/cases/${encodeURIComponent(id!)}`);
  if (query.isPending) return <Loading />; if (query.error) return <Failure error={query.error} retry={() => { void query.refetch(); }} />;
  const item = query.data, direction = directions.find((value) => value.scenario === item.case_type)!;
  return <><Link className="back-link" to={`${direction.path}/cases`}>{t("backList")}</Link><PageHeading title={item.person_name} copy={`${t(direction.name)} · ${item.event_date}`} /><div className="actions" style={{ marginBottom: 24 }}><Link className="button secondary" to={`/cases/${id}/edit`}>{t("caseEdit")}</Link><Link className="button" to={`/surveys/new?scenario=${item.case_type}`}>{t("newSurvey")}</Link></div><div className="panel stack"><h2>{t("caseContext")}</h2><p>{item.context ?? t("noContext")}</p><p>{t("department")}: {item.department ?? t("noDepartment")}</p><h2>{t("caseHistory")}</h2>{item.invitations.length === 0 ? <p>{t("noCaseHistory")}</p> : <ul className="case-history">{item.invitations.map((invitation) => <li key={invitation.id}><Link to={`/surveys/${invitation.survey_id}/collection`}>{invitation.survey_title}</Link><span className="badge">{t({ pending: "collectPending", issued: "collectIssued", completed: "collectCompleted", expired: "collectExpired", revoked: "collectRevoked", closed: "collectClosed" }[invitation.status])}</span>{invitation.response_id && <Link to={`/surveys/${invitation.survey_id}/responses/${invitation.response_id}`}>{t("collectViewResponse")}</Link>}</li>)}</ul>}</div><div style={{ marginTop: 24 }}><ActionSection caseId={item.id} /></div></>;
}
function CaseForm({ initial, type }: { initial?: CaseRead; type: "onboarding" | "exit" }) {
  const { t } = useTranslation(); const session = useSession(), client = useQueryClient(), navigate = useNavigate(); const owner = session.identity!.user.id;
  const bufferKey = `case-form:${owner}:${initial?.id ?? `new:${type}`}`;
  const directory = useWorkspaceQuery<{ id: string; email: string }[]>("/cases/hr-directory");
  const defaults = { case_type: initial?.case_type ?? type, person_name: initial?.person_name ?? "", event_date: initial?.event_date ?? "", department: initial?.department ?? "", context: initial?.context ?? "", responsible_hr_id: initial?.responsible_hr_id ?? "", synthetic_acknowledged: false };
  const form = useForm<CaseInput>({ defaultValues: (session.buffers.get(bufferKey) as { values: CaseInput } | undefined)?.values ?? defaults, resolver: zodResolver(caseSchema) }); const values = useWatch({ control: form.control });
  const [finished, setFinished] = useState<string | null>(null);
  const mutation = useMutation({ mutationFn: (input: CaseInput) => {
    if (!session.auth) throw new ApiError(401, "Authentication required");
    const { case_type, ...rest } = input;
    const body = { ...rest, department: rest.department || null, context: rest.context || null, responsible_hr_id: rest.responsible_hr_id || null, ...(initial ? { expected_revision: initial.revision } : { case_type }) };
    return request<CaseRead>(`/cases${initial ? "/" + initial.id : ""}`, { method: initial ? "PATCH" : "POST", csrf: session.auth.csrf_token, body });
  }, onSuccess: (saved) => { session.buffers.delete(bufferKey); if (client.getQueryData<Auth | null>(["session"])?.user.id !== owner) return; client.setQueryData(["workspace", owner, `/cases/${saved.id}`], saved); void client.invalidateQueries({ queryKey: ["workspace", owner, "/cases"] }); setFinished(saved.id); } });
  const dirty = JSON.stringify(values) !== JSON.stringify(defaults);
  useEffect(() => { if ((dirty || mutation.isPending) && !finished) session.buffers.set(bufferKey, { values, inFlight: mutation.isPending }); else session.buffers.delete(bufferKey); }, [values, dirty, mutation.isPending, finished, session.buffers, bufferKey]);
  useEffect(() => { if (finished) navigate(`/cases/${finished}`, { replace: true }); }, [finished, navigate]);
  return <><NavigationGuard dirty={dirty && !finished} saving={mutation.isPending} onDiscard={() => session.buffers.delete(bufferKey)} /><Link className="back-link" to={initial ? `/cases/${initial.id}` : type === "exit" ? "/exits/cases" : "/adaptation/cases"}>{t("backList")}</Link><PageHeading title={t(initial ? "caseEdit" : "caseCreate")} copy={t("caseCreateCopy")} />
    <form className={`panel stack ${styles.form}`} noValidate onSubmit={form.handleSubmit((input) => { if (!mutation.isPending) mutation.mutate(input); })}><fieldset className="stack editor-fields" disabled={mutation.isPending || !session.auth}>
      {Object.keys(form.formState.errors).length > 0 && <p role="alert" className="error">{t("caseInvalid")}</p>}{mutation.error && <p role="alert" className="error">{t(mutation.error instanceof ApiError && mutation.error.status === 409 ? "caseConflict" : "caseError")}</p>}
      <label>{t("caseName")}<input maxLength={120} required aria-invalid={!!form.formState.errors.person_name} {...form.register("person_name")} /></label><label>{t("caseDate")}<input type="date" required aria-invalid={!!form.formState.errors.event_date} {...form.register("event_date")} /></label>
      <label>{t("department")}<input maxLength={120} {...form.register("department")} /></label><label>{t("caseContext")}<textarea maxLength={2000} {...form.register("context")} /></label>
      <label>{t("caseOwner")}<select aria-label={t("caseOwner")} {...form.register("responsible_hr_id")}><option value="">{t("caseNoOwner")}</option>{directory.data?.map((user) => <option key={user.id} value={user.id}>{user.email}</option>)}</select></label>{directory.error && <Failure error={directory.error} retry={() => { void directory.refetch(); }} />}
      <label className="checkbox"><input type="checkbox" {...form.register("synthetic_acknowledged")} />{t("caseSynthetic")}</label><div><button>{t("caseSave")}</button></div>
    </fieldset></form></>;
}
export function CaseFormPage() {
  const { id } = useParams(); const [params] = useSearchParams(); const query = useWorkspaceQuery<CaseRead>(`/cases/${id}`, !!id); const [held, setHeld] = useState<CaseRead | null>(null);
  useEffect(() => { if (query.data && !held) setHeld(query.data); }, [query.data, held]);
  if (id && !held) return query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : <Loading />;
  return <CaseForm key={id ?? "new"} initial={held ?? undefined} type={params.get("scenario") === "exit" ? "exit" : "onboarding"} />;
}
