import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { request } from "../api";
import type { Survey, Template } from "../api";
import { useSession, useWorkspaceQuery } from "../app/session";
import Editor from "../features/surveys/Editor";
import { directions, listPath } from "../features/surveys/directions";
import CollectionPanel from "../features/surveys/CollectionPanel";
import { personal } from "../features/surveys/collection-policy";
import { SeriesCheck, SeriesPanel } from "../features/overview/SeriesPanel";
import AnalysisPanel from "../features/reports/AnalysisPanel";
import { ActionSection } from "../features/actions/ActionUI";
import { NavigationGuard } from "../shared/ui/NavigationGuard";
import { Empty, Failure, Loading, Status } from "../shared/ui/States";
import { PageHeading } from "./Workspace";
import styles from "./Workspace.module.css";

function StepBar({ step, surveyId, isKk }: { step: 1 | 2 | 3 | 4; surveyId?: string; isKk: boolean }) {
  const steps = [
    { num: 1, label: isKk ? "1. Негізгі" : "1. Основное", to: surveyId ? `/surveys/${surveyId}/overview` : undefined },
    { num: 2, label: isKk ? "2. Сұрақтар" : "2. Вопросы", to: surveyId ? `/surveys/${surveyId}/questions` : undefined },
    { num: 3, label: isKk ? "3. Сілтемелер мен іске қосу" : "3. Ссылки и запуск", to: surveyId ? `/surveys/${surveyId}/collection` : undefined },
    { num: 4, label: isKk ? "4. Нәтижелер" : "4. Результаты", to: surveyId ? `/surveys/${surveyId}/results` : undefined },
  ];

  return (
    <div className={styles.steps}>
      {steps.map((item) => {
        const active = item.num === step;
        const passed = item.num < step;
        const barColor = active ? "var(--primary)" : passed ? "var(--success)" : "var(--line)";
        const content = (
          <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
            <div style={{ height: "4px", borderRadius: "999px", background: barColor }} />
            <span style={{ fontSize: "0.78rem", fontWeight: active ? 600 : 400, color: active ? "var(--ink)" : "var(--muted)" }}>
              {item.label}
            </span>
          </div>
        );
        return item.to ? (
          <Link key={item.num} to={item.to} aria-current={active ? "step" : undefined} style={{ textDecoration: "none" }}>{content}</Link>
        ) : (
          <div key={item.num}>{content}</div>
        );
      })}
    </div>
  );
}

type CreateInput = { title: string; scenario: string; template_id: string; objective: string; company_context: string };

export function NewSurvey() {
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const session = useSession();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const templates = useWorkspaceQuery<Template[]>("/surveys/templates");
  const paramScenario = params.get("scenario");
  const defaultScenario = directions.some((item) => item.scenario === paramScenario) ? paramScenario! : "onboarding";

  const initial: CreateInput = {
    title: "",
    template_id: "",
    scenario: defaultScenario,
    objective: "",
    company_context: "",
  };

  const [form, setForm] = useState<CreateInput>(() => (session.buffers.get("new-survey") as CreateInput) ?? initial);
  const [error, setError] = useState("");
  const [createdId, setCreatedId] = useState<string | null>(null);
  const dirty = !!(form.title || form.objective || form.company_context || form.template_id);

  useEffect(() => {
    if (dirty) session.buffers.set("new-survey", form);
    else session.buffers.delete("new-survey");
  }, [form, dirty, session.buffers]);

  const mutation = useMutation({
    mutationFn: () => {
      if (!session.auth) throw new Error("Session is locked");
      return request<Survey>("/surveys", {
        method: "POST",
        csrf: session.auth.csrf_token,
        body: {
          ...form,
          title: form.title.trim(),
          objective: form.objective || null,
          company_context: form.company_context || null,
        },
      });
    },
    onSuccess: (survey) => {
      session.buffers.delete("new-survey");
      client.setQueryData(["workspace", session.auth!.user.id, `/surveys/${survey.id}`], survey);
      void client.invalidateQueries({ queryKey: ["workspace", session.auth!.user.id, "/surveys"] });
      setCreatedId(survey.id);
    },
  });

  useEffect(() => {
    if (createdId) navigate(`/surveys/${createdId}/questions`, { replace: true });
  }, [createdId, navigate]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!form.template_id) {
      setError(t("editorTemplateError"));
      return;
    }
    if (form.title.trim().length < 3) {
      setError(t("titleError"));
      return;
    }
    setError("");
    mutation.mutate();
  }

  function field(key: keyof CreateInput, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  function selectDirection(scenario: string) {
    if (form.scenario === scenario) return;
    const previous = templates.data?.find((item) => item.id === form.template_id);
    setError("");
    setForm((current) => ({
      ...current,
      scenario,
      template_id: "",
      title: previous && [previous.title_ru, previous.title_kk].includes(current.title) ? "" : current.title,
      objective: previous && [previous.description_ru, previous.description_kk].includes(current.objective) ? "" : current.objective,
    }));
  }

  function selectTemplate(item: Template) {
    const autoTitle = isKk ? item.title_kk : item.title_ru;
    const autoGoal = isKk ? item.description_kk : item.description_ru;
    setError("");
    setForm((current) => {
      const previous = templates.data?.find((base) => base.id === current.template_id);
      const isAutoTitle = !current.title.trim() || current.title === previous?.title_ru || current.title === previous?.title_kk;
      const isAutoGoal = !current.objective.trim() || current.objective === previous?.description_ru || current.objective === previous?.description_kk;
      return {
        ...current,
        template_id: item.id!,
        title: isAutoTitle ? autoTitle : current.title,
        objective: isAutoGoal ? autoGoal : current.objective,
      };
    });
  }

  const filteredTemplates = templates.data?.filter((item) => item.scenario === form.scenario) ?? [];

  return (
    <>
      <NavigationGuard dirty={dirty && !createdId} onDiscard={() => session.buffers.delete("new-survey")} />
      <Link className="back-link" to="/surveys">{t("backList")}</Link>
      <PageHeading title={t("newSurvey")} copy={t("newSurveyCopy")} />
      {templates.isPending && <Loading />}
      {templates.error && <Failure error={templates.error} retry={() => { void templates.refetch(); }} />}

      <form className={`panel stack ${styles.form}`} onSubmit={submit}>
        <StepBar step={1} isKk={isKk} />
        <fieldset className="stack editor-fields" disabled={mutation.isPending || !session.auth}>
          {error && <p role="alert" className="error">{error}</p>}
          {mutation.error && <Failure error={mutation.error} />}

          <div>
            <p style={{ fontSize: "0.84rem", fontWeight: 600, marginBottom: "10px", color: "var(--ink)" }}>
              {isKk ? "Кімге сауалнама жүргіземіз?" : "Кого опрашиваем?"}
            </p>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "10px" }}>
              {directions.map((item) => (
                <button
                  key={item.scenario}
                  type="button"
                  className={form.scenario === item.scenario ? "" : "secondary"}
                  aria-pressed={form.scenario === item.scenario}
                  onClick={() => selectDirection(item.scenario)}
                >
                  {t(item.name)}
                </button>
              ))}
            </div>
          </div>

          <div>
            <p style={{ fontSize: "0.84rem", fontWeight: 600, marginBottom: "10px", color: "var(--ink)" }}>
              {isKk ? "Дайын үлгіні таңдаңыз" : "Выберите готовый шаблон"}
            </p>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 240px), 1fr))", gap: "12px" }}>
              {filteredTemplates.map((item) => {
                const selected = form.template_id === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => selectTemplate(item)}
                    style={{
                      textAlign: "left",
                      padding: "16px",
                      borderRadius: "12px",
                      border: selected ? "2px solid var(--primary)" : "1px solid var(--line)",
                      background: selected ? "var(--primary-soft)" : "var(--canvas)",
                      color: "var(--ink)",
                      display: "flex",
                      flexDirection: "column",
                      gap: "6px",
                      cursor: "pointer",
                    }}
                  >
                    <strong style={{ fontSize: "0.92rem" }}>{isKk ? item.title_kk : item.title_ru}</strong>
                    <span style={{ fontSize: "0.78rem", color: "var(--muted)", fontWeight: 400, lineHeight: 1.45 }}>
                      {isKk ? item.description_kk : item.description_ru}
                    </span>
                    <span style={{ fontSize: "0.74rem", color: "var(--primary)", marginTop: "4px", fontWeight: 600 }}>
                      {t("questionCount", { count: item.questions.length })}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          <label>
            {t("title")}
            <input
              autoComplete="off"
              required
              maxLength={120}
              placeholder={isKk ? "Мысалы: Қараша айындағы команда күйі" : "Например: Опрос новичков — ноябрь"}
              value={form.title}
              onChange={(event) => field("title", event.target.value)}
            />
          </label>

          <details>
            <summary style={{ cursor: "pointer", fontSize: "0.82rem", color: "var(--muted)" }}>
              {isKk ? "Қосымша: мақсаты және ескертпе (міндетті емес)" : "Дополнительно: цель и заметка (необязательно)"}
            </summary>
            <div className="stack" style={{ marginTop: "12px" }}>
              <label>
                {t("objective")} <span className="optional">({t("optional")})</span>
                <textarea maxLength={2000} value={form.objective} onChange={(event) => field("objective", event.target.value)} />
              </label>
              <label>
                {t("context")} <span className="optional">({t("optional")})</span>
                <textarea maxLength={2000} value={form.company_context} onChange={(event) => field("company_context", event.target.value)} />
              </label>
            </div>
          </details>

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", paddingTop: "8px", borderTop: "1px solid var(--line)" }}>
            <span style={{ fontSize: "0.8rem", color: "var(--muted)" }}>{isKk ? "Жоба ретінде сақталады" : "Сохранится как черновик"}</span>
            <button disabled={!templates.data?.length || !form.template_id}>
              {isKk ? "Сұрақтарға өту →" : "Перейти к вопросам →"}
            </button>
          </div>
        </fieldset>
      </form>
    </>
  );
}

export function SurveyPage() {
  const { id, tab = "overview" } = useParams();
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const session = useSession();
  const query = useWorkspaceQuery<Survey>(`/surveys/${encodeURIComponent(id!)}`);
  const [held, setHeld] = useState<Survey | null>(null);
  const [analysisDirty, setAnalysisDirty] = useState(false);
  const analysisChanged = useCallback((value: boolean) => setAnalysisDirty(value), []);

  useEffect(() => {
    if (query.data) setHeld(query.data);
  }, [query.data]);

  if (!held) return query.error ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : <Loading />;

  const survey = query.data ?? held;
  const destination = listPath(survey.scenario);
  if (!["overview", "questions", "collection", "results", "actions"].includes(tab)) {
    return <Empty title={t("notFound")} description={t("missingCopy")} to={`/surveys/${id}/overview`} action={t("surveyOverview")} />;
  }

  const currentStep: 1 | 2 | 3 | 4 =
    tab === "overview" ? 1 : tab === "questions" ? 2 : tab === "collection" ? 3 : 4;

  return (
    <>
      {tab !== "questions" && (
        <NavigationGuard
          includeSearch
          ignoreSearchParams={["ai_job"]}
          dirty={analysisDirty}
          onDiscard={() => {
            session.buffers.delete(`report:${id}`);
            for (const key of session.buffers.keys()) {
              if (key.startsWith(`analysis:${session.identity!.user.id}:${id}:`)) session.buffers.delete(key);
            }
            setAnalysisDirty(false);
          }}
        />
      )}
      <Link className="back-link" to={destination}>{t("backList")}</Link>
      <PageHeading title={survey.title} />
      <div className={styles.metadata}>
        <Status status={survey.status} />
        <span>{t("questionCount", { count: survey.questions.length })}</span>
      </div>
      {survey.series_id && survey.status === "draft" && tab !== "overview" && <SeriesCheck survey={survey} />}

      <StepBar step={currentStep} surveyId={survey.id} isKk={isKk} />

      {tab === "overview" && (
        <section className="panel stack">
          <h2>{t("objective")}</h2>
          <p>{survey.objective || t("noObjective")}</p>
          <h2>{t("participation")}</h2>
          <p>{t(personal(survey) ? "collectPersonal" : "collectCommon")}</p>
          <div>
            <Link className="button" to={`/surveys/${id}/${survey.status === "draft" ? "questions" : survey.status === "published" ? "collection" : "results"}`}>
              {t(survey.status === "draft" ? "edit" : survey.status === "published" ? "collectionTab" : "report")}
            </Link>
          </div>
        </section>
      )}
      {tab === "overview" && <SeriesPanel key={survey.id} survey={survey} />}
      {tab === "questions" && <Editor survey={held} latest={query.data} />}
      {tab === "collection" && <CollectionPanel survey={survey} />}
      {tab === "results" &&
        (survey.status === "draft" ? (
          <Empty title={t("noSignals")} description={t("draftCollectionCopy")} to={`/surveys/${id}/collection`} action={t("collectionTab")} />
        ) : (
          <AnalysisPanel survey={survey} onDirtyChange={analysisChanged} />
        ))}
      {(tab === "actions" || (tab === "results" && survey.status !== "draft")) && (
        <ActionSection surveyId={survey.id} closed={survey.status === "closed"} />
      )}
    </>
  );
}