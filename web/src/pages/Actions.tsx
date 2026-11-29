import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { ApiError, request } from "../api";
import type { Auth } from "../api";
import { useSession, useWorkspaceQuery } from "../app/session";
import { directions } from "../features/surveys/directions";
import { FieldSummary, SourceCard, actionTime } from "../features/actions/ActionUI";
import type { ActionEvent, ActionFields, ActionPage, ActionSource, HRAction } from "../features/actions/types";
import { fields, sourceQuery, statusKey } from "../features/actions/types";
import { Empty, Failure, Loading } from "../shared/ui/States";
import { NavigationGuard } from "../shared/ui/NavigationGuard";
import { PageHeading } from "./Workspace";

const statuses = ["planned", "in_progress", "completed", "cancelled"] as const;
const filterNames = ["q", "owner", "status", "scenario", "deadline", "due_from", "due_to"] as const;
type Filters = Record<(typeof filterNames)[number], string>;

export function Actions() {
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const session = useSession();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const encoded = params.toString();
  const [form, setForm] = useState<Filters>(() => Object.fromEntries(filterNames.map((key) => [key, params.get(key) ?? ""])) as Filters);
  const [invalid, setInvalid] = useState(false);
  const [movingId, setMovingId] = useState<string | null>(null);

  useEffect(() => {
    setForm(Object.fromEntries(filterNames.map((key) => [key, new URLSearchParams(encoded).get(key) ?? ""])) as Filters);
  }, [encoded]);

  const query = useWorkspaceQuery<ActionPage>(`/actions${encoded ? "?" + encoded : ""}`);

  const quickMove = useMutation({
    mutationFn: async ({ item, nextStatus }: { item: HRAction; nextStatus: ActionFields["status"] }) => {
      if (!session.auth) throw new ApiError(401, "Authentication required");
      setMovingId(item.id);
      return request<HRAction>(`/actions/${item.id}`, {
        method: "PATCH",
        csrf: session.auth.csrf_token,
        body: {
          ...fields(item),
          status: nextStatus,
          expected_revision: item.revision,
          request_id: crypto.randomUUID(),
        },
      });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["workspace"] });
    },
    onSettled: () => {
      setMovingId(null);
    },
  });

  function field(key: keyof Filters, value: string) {
    setForm((old) => ({ ...old, [key]: value }));
  }

  const columns = [
    { key: "planned", title: isKk ? "Істеу керек" : "Надо сделать", color: "var(--muted)", next: "in_progress" as const, nextLabel: isKk ? "Жұмысқа алу →" : "Взять в работу →" },
    { key: "in_progress", title: isKk ? "Жұмыста" : "В работе", color: "var(--primary)", next: "completed" as const, nextLabel: isKk ? "✓ Дайын" : "✓ Готово" },
    { key: "completed", title: isKk ? "Дайын" : "Готово", color: "var(--success)", next: "in_progress" as const, nextLabel: isKk ? "← Жұмысқа қайтару" : "← Вернуть в работу" },
  ] as const;

  const items = query.data?.items ?? [];
  const overdueCount = items.filter((i) => i.overdue).length;

  return (
    <>
      <PageHeading
        title={t("actions")}
        copy={
          isKk
            ? `Барлығы: ${items.length} · Мерзімі өткен: ${overdueCount}. Мәртебені бір басумен ауыстырыңыз.`
            : `Всего задач: ${items.length} · Просрочено: ${overdueCount}. Двигайте задачи по колонкам в один клик.`
        }
      />

      {["survey_id", "case_id", "response_id", "analysis_version_id", "theme_id"].some((key) => params.has(key)) && (
        <p className="notice">{t("acScope")} · <Link to="/actions">{t("acAll")}</Link></p>
      )}

      <details open={!!encoded} style={{ marginBottom: "20px" }}>
        <summary style={{ cursor: "pointer", fontSize: "0.86rem", color: "var(--muted)", fontWeight: 500 }}>
          {isKk ? "Іздеу және сүзгілер" : "Поиск и фильтры"} {encoded ? "(включены)" : ""}
        </summary>
        <form
          className="panel stack action-filters"
          style={{ marginTop: "12px" }}
          onSubmit={(event) => {
            event.preventDefault();
            if (form.due_from && form.due_to && form.due_from > form.due_to) {
              setInvalid(true);
              return;
            }
            setInvalid(false);
            const next = new URLSearchParams(params);
            next.delete("offset");
            filterNames.forEach((key) => {
              if (form[key]) next.set(key, form[key]);
              else next.delete(key);
            });
            setParams(next);
          }}
        >
          <div className="action-filter-grid">
            <label>{t("acSearch")}<input type="search" maxLength={120} value={form.q} onChange={(event) => field("q", event.target.value)} /></label>
            <label>{t("acOwner")}<input maxLength={120} value={form.owner} onChange={(event) => field("owner", event.target.value)} /></label>
            <label>
              {t("scenario")}
              <select value={form.scenario} onChange={(event) => field("scenario", event.target.value)}>
                <option value="">{t("acAllDirections")}</option>
                {directions.map((direction) => <option key={direction.scenario} value={direction.scenario}>{t(direction.name)}</option>)}
              </select>
            </label>
          </div>
          {invalid && <p role="alert" className="error">{t("acBadPeriod")}</p>}
          <div className="actions">
            <button>{t("acApply")}</button>
            <Link to="/actions">{t("acReset")}</Link>
          </div>
        </form>
      </details>

      {quickMove.error && <p role="alert" className="error" style={{ marginBottom: "12px" }}>{t("acError")}</p>}

      {query.isPending ? (
        <Loading />
      ) : query.error ? (
        <Failure error={query.error} retry={() => { void query.refetch(); }} />
      ) : items.length === 0 ? (
        <Empty
          title={t(encoded ? "acEmptyFilter" : "acNone")}
          description={t(encoded ? "acEmptyFilterCopy" : "acNoneCopy")}
          to={encoded ? "/actions" : "/surveys"}
          action={t(encoded ? "acReset" : "goSurveys")}
        />
      ) : (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(270px, 1fr))",
            gap: "18px",
            alignItems: "start",
          }}
        >
          {columns.map((col) => {
            const cards = items.filter((item) => item.status === col.key);
            return (
              <section
                key={col.key}
                style={{
                  background: "var(--surface)",
                  border: "1px solid var(--line)",
                  borderRadius: "14px",
                  padding: "16px",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "14px", paddingBottom: "10px", borderBottom: `2px solid ${col.color}` }}>
                  <h2 style={{ fontSize: "0.95rem", margin: 0 }}>{col.title}</h2>
                  <span style={{ fontSize: "0.8rem", fontWeight: 600, color: col.color }}>{cards.length}</span>
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                  {cards.length === 0 ? (
                    <p style={{ fontSize: "0.8rem", color: "var(--muted)", margin: "8px 0" }}>
                      {isKk ? "Бос" : "Пусто"}
                    </p>
                  ) : (
                    cards.map((item) => (
                      <article
                        key={item.id}
                        style={{
                          padding: "14px",
                          borderRadius: "10px",
                          border: item.overdue ? "1px solid var(--danger)" : "1px solid var(--line)",
                          background: item.overdue ? "var(--danger-bg)" : "var(--canvas)",
                          display: "flex",
                          flexDirection: "column",
                          gap: "8px",
                        }}
                      >
                        <div style={{ fontSize: "0.72rem", color: "var(--muted)" }}>
                          {item.survey_title}
                          {item.source_snapshot.person_name ? ` · ${item.source_snapshot.person_name}` : ""}
                        </div>
                        <Link
                          to={`/actions/${item.id}`}
                          style={{
                            fontSize: "0.88rem",
                            fontWeight: 600,
                            lineHeight: 1.4,
                            color: "var(--ink)",
                            textDecoration: "none",
                          }}
                        >
                          {item.description}
                        </Link>
                        <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", fontSize: "0.75rem", color: "var(--muted)" }}>
                          {item.owner && <span>👤 {item.owner}</span>}
                          {item.due_date && (
                            <span style={{ color: item.overdue ? "var(--danger)" : "var(--muted)", fontWeight: item.overdue ? 600 : 400 }}>
                              📅 {item.due_date}
                            </span>
                          )}
                        </div>
                        {!item.read_only && (
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", marginTop: "4px", paddingTop: "8px", borderTop: "1px solid var(--line)" }}>
                            <button
                              type="button"
                              className={col.key === "in_progress" ? "" : "secondary"}
                              disabled={movingId === item.id || !session.auth}
                              style={{ fontSize: "0.75rem", padding: "6px 10px" }}
                              onClick={() => quickMove.mutate({ item, nextStatus: col.next })}
                            >
                              {movingId === item.id ? "…" : col.nextLabel}
                            </button>
                            <Link to={`/actions/${item.id}`} style={{ fontSize: "0.75rem", color: "var(--muted)", textDecoration: "none" }}>
                              {isKk ? "Толығырақ" : "Детали"}
                            </Link>
                          </div>
                        )}
                      </article>
                    ))
                  )}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </>
  );
}

type Draft = { value: ActionFields; requestId: string; expectedRevision: number };
const empty: ActionFields = { description: "", owner: null, due_date: null, status: "planned", expected_result: "", effect_state: "not_assessed", observed_result: "", cancellation_note: "" };

function ActionForm({ initial, source }: { initial?: HRAction; source: ActionSource }) {
  const { t, i18n } = useTranslation();
  const session = useSession();
  const client = useQueryClient();
  const navigate = useNavigate();
  const owner = session.identity!.user.id;
  const proposed = source.source_snapshot.ai_proposal;
  const initialFields = initial ? fields(initial) : proposed ? { ...empty, description: proposed.description, expected_result: proposed.expected_result } : empty;
  const bufferKey = `action-form:${owner}:${initial?.id ?? sourceQuery(source).toString()}`;
  const [draft, setDraft] = useState<Draft>(() => (session.buffers.get(bufferKey) as { draft: Draft } | undefined)?.draft ?? { value: initialFields, expectedRevision: initial?.revision ?? 0, requestId: crypto.randomUUID() });
  const [baseline, setBaseline] = useState(() => JSON.stringify(initialFields));
  const [errors, setErrors] = useState<string[]>([]);
  const [saved, setSaved] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [created, setCreated] = useState<string | null>(null);
  const value = draft.value;
  const dirty = JSON.stringify(value) !== baseline;

  const mutation = useMutation({
    mutationFn: () => {
      if (!session.auth) throw new ApiError(401, "Authentication required");
      const input = { ...value, request_id: draft.requestId, ...(initial ? { expected_revision: draft.expectedRevision } : { ...Object.fromEntries(sourceQuery(source)), ...(source.ai_job_id ? { ai_action_index: source.ai_action_index } : {}) }) };
      return request<HRAction>(`/actions${initial ? "/" + initial.id : ""}`, { method: initial ? "PATCH" : "POST", csrf: session.auth.csrf_token, body: input });
    },
    onSuccess: (action) => {
      if (client.getQueryData<Auth | null>(["session"])?.user.id !== owner) return;
      setUncertain(false); setSaved(true); session.buffers.delete(bufferKey);
      setDraft({ value: fields(action), expectedRevision: action.revision, requestId: crypto.randomUUID() });
      setBaseline(JSON.stringify(fields(action)));
      client.setQueryData(["workspace", owner, `/actions/${action.id}`], action);
      void client.invalidateQueries({ queryKey: ["workspace", owner] });
      if (!initial) setCreated(action.id);
    },
    onError: (error) => {
      setUncertain(!(error instanceof ApiError) || error.status >= 500);
      if (initial) void client.invalidateQueries({ queryKey: ["workspace", owner, `/actions/${initial.id}`] });
    },
  });

  useEffect(() => {
    if ((dirty || mutation.isPending) && !created) session.buffers.set(bufferKey, { draft, inFlight: mutation.isPending });
    else session.buffers.delete(bufferKey);
  }, [dirty, draft, mutation.isPending, created, bufferKey, session.buffers]);

  useEffect(() => { if (created) navigate(`/actions/${created}`, { replace: true }); }, [created, navigate]);
  useEffect(() => { if (errors.length) document.getElementById("action-" + errors[0])?.focus(); }, [errors]);

  function change(patch: Partial<ActionFields>) {
    setSaved(false); setErrors([]); mutation.reset();
    setDraft((old) => ({ ...old, value: { ...old.value, ...patch }, requestId: crypto.randomUUID() }));
  }

  function submit() {
    const invalid = [
      ...(value.description.trim().length < 3 ? ["description"] : []),
      ...(value.status === "cancelled" && !value.cancellation_note.trim() ? ["cancellation_note"] : []),
      ...(value.effect_state === "observed" && !value.observed_result.trim() ? ["observed_result"] : []),
    ];
    setErrors(invalid);
    if (!invalid.length && !mutation.isPending) mutation.mutate();
  }

  const disabled = !session.auth || mutation.isPending || uncertain || !!initial?.read_only;
  return (
    <>
      <NavigationGuard includeSearch dirty={dirty && !created} saving={mutation.isPending} onDiscard={() => session.buffers.delete(bufferKey)} />
      <Link className="back-link" to={source.source_url}>← {t("acBackSource")}</Link>
      <PageHeading title={t(initial ? "acTitle" : "acCreate")} copy={initial ? `${t("acRevision")} ${initial.revision} · ${initial.updated_by || t("acAuthorUnknown")}` : t("acCreateCopy")} />
      <SourceCard source={source} />
      {initial && initial.revision > draft.expectedRevision && <aside className="notice stack"><strong>{t("acLatest")}: {initial.revision}</strong><FieldSummary value={initial} /><div className="actions"><button type="button" className="secondary" disabled={mutation.isPending || uncertain || initial.read_only} onClick={() => { if (window.confirm(t("acCompareConfirm"))) { setDraft((old) => ({ ...old, expectedRevision: initial.revision, requestId: crypto.randomUUID() })); mutation.reset(); } }}>{t("acUseMine")}</button><button type="button" className="secondary" disabled={mutation.isPending || uncertain} onClick={() => { if (window.confirm(t("acLoadConfirm"))) { setDraft({ value: fields(initial), expectedRevision: initial.revision, requestId: crypto.randomUUID() }); setBaseline(JSON.stringify(fields(initial))); mutation.reset(); } }}>{t("acUseServer")}</button></div></aside>}
      <form className="panel stack action-form" noValidate onSubmit={(event) => { event.preventDefault(); submit(); }}>
        {initial?.overdue && <p className="notice">{t("acOverdue")} · {initial.as_of_date}</p>}
        {initial?.completed_at && <p>{t("acCompletedAt")}: {actionTime(initial.completed_at, i18n.language === "kk")}</p>}
        {initial?.status === "completed" && !initial.completed_at && <p>{t("acCompletionUnknown")}</p>}
        {initial?.read_only && <p className="notice">{t("acRemoved")}</p>}
        {saved && <p role="status">{t("acSaved")}</p>}
        {errors.length > 0 && <p role="alert" className="error">{t("acInvalid")}</p>}
        {mutation.error && <p role="alert" className="error">{t(uncertain ? "acUncertain" : mutation.error instanceof ApiError && mutation.error.status === 409 ? "acConflict" : mutation.error instanceof ApiError && mutation.error.status === 422 ? "acInvalid" : "acError")}</p>}
        <fieldset className="stack editor-fields" disabled={disabled}>
          <label>{t("acDescription")}<textarea id="action-description" rows={4} required maxLength={1000} aria-invalid={errors.includes("description")} value={value.description} onChange={(event) => change({ description: event.target.value })} /></label>
          <div className="action-filter-grid">
            <label>{t("acOwner")}<input maxLength={120} value={value.owner ?? ""} onChange={(event) => change({ owner: event.target.value || null })} /></label>
            <label>{t("acDue")}<input type="date" value={value.due_date ?? ""} onChange={(event) => change({ due_date: event.target.value || null })} /></label>
            <label>{t("acStatus")}<select value={value.status} onChange={(event) => change({ status: event.target.value as ActionFields["status"] })}>{statuses.map((status) => <option key={status} value={status}>{t(statusKey[status])}</option>)}</select></label>
          </div>
          {value.status === "cancelled" && <label>{t("acCancelNote")}<textarea id="action-cancellation_note" required maxLength={2000} aria-invalid={errors.includes("cancellation_note")} value={value.cancellation_note} onChange={(event) => change({ cancellation_note: event.target.value })} /></label>}
          <label>{t("acExpected")}<textarea maxLength={2000} value={value.expected_result} onChange={(event) => change({ expected_result: event.target.value })} /></label>
          <label>{t("acEffect")}<select value={value.effect_state} onChange={(event) => { const state = event.target.value as ActionFields["effect_state"]; if (state === "not_assessed" && value.observed_result && !window.confirm(t("acClearEffect"))) return; change({ effect_state: state, observed_result: state === "not_assessed" ? "" : value.observed_result }); }}><option value="not_assessed">{t("acNotAssessed")}</option><option value="observed">{t("acObserved")}</option></select></label>
          {value.effect_state === "observed" && <label>{t("acObservedText")}<textarea id="action-observed_result" required maxLength={4000} aria-invalid={errors.includes("observed_result")} value={value.observed_result} onChange={(event) => change({ observed_result: event.target.value })} /></label>}
        </fieldset>
        <div className="actions"><button disabled={!session.auth || mutation.isPending || !!initial?.read_only || !!initial && !dirty}>{t(mutation.isPending ? "acSaving" : "acSave")}</button><Link to="/actions">{t("acAll")}</Link></div>
      </form>
    </>
  );
}

export function NewAction() {
  const [params] = useSearchParams();
  const query = useWorkspaceQuery<ActionSource>(`/actions/source?${params}`);
  const [held, setHeld] = useState<ActionSource | null>(null);
  useEffect(() => { if (query.data) setHeld(query.data); }, [query.data]);
  const source = query.data ?? held;
  return source ? <div className="stack"><ActionForm source={source} /></div> : query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : <Loading />;
}

export function ActionDetail() {
  const { id } = useParams();
  const { t, i18n } = useTranslation();
  const query = useWorkspaceQuery<HRAction>(`/actions/${encodeURIComponent(id!)}`);
  const history = useWorkspaceQuery<ActionEvent[]>(`/actions/${encodeURIComponent(id!)}/history`);
  const [held, setHeld] = useState<HRAction | null>(null);
  useEffect(() => { if (query.data) setHeld(query.data); }, [query.data]);
  const action = query.data ?? held;
  if (!action) return query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : <Loading />;
  return (
    <div className="stack">
      <ActionForm initial={action} source={action} />
      <section className="panel stack action-history">
        <h2>{t("acHistory")}</h2>
        {action.legacy_id && <p>{t("acMigrated")}</p>}
        {history.isPending ? <Loading /> : history.error ? <Failure error={history.error} retry={() => { void history.refetch(); }} /> : history.data.map((event) => (
          <details key={event.revision}>
            <summary>{t("acRevision")} {event.revision} · {t(event.kind === "legacy_migrated" ? "acMigrated" : event.kind === "legacy_removed" ? "acLegacyRemoved" : event.kind.endsWith("created") ? "acCreated" : "acUpdated")} · {event.actor ?? t("acAuthorUnknown")} · {actionTime(event.created_at, i18n.language === "kk")}</summary>
            <FieldSummary value={event.snapshot} />
          </details>
        ))}
      </section>
    </div>
  );
}