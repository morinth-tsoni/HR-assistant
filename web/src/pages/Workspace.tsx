import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { request } from "../api";
import type { Survey } from "../api";
import { useSession, useWorkspaceQuery } from "../app/session";
import { directions } from "../features/surveys/directions";
import type { Direction } from "../features/surveys/directions";
import { editable, historical } from "../features/surveys/rules";
import { Empty, Failure, Loading, Status } from "../shared/ui/States";
import { Icon } from "../shared/ui/Icon";
import { personal, legacyReport } from "../features/surveys/collection-policy";
import styles from "./Workspace.module.css";

export function PageHeading({ title, copy, create }: { title: string; copy?: string; create?: string }) {
  const { t } = useTranslation();
  return (
    <div className={styles.intro}>
      <div>
        <h1 tabIndex={-1}>{title}</h1>
        {copy && <p>{copy}</p>}
      </div>
      {create && (
        <Link className="button" to={create}>
          <Icon name="plus" size={18} />
          {t("newSurvey")}
        </Link>
      )}
    </div>
  );
}

export function DirectionTabs({ direction }: { direction: Direction }) {
  const { t } = useTranslation();
  return (
    <nav className={styles.tabs} aria-label={t(direction.name)}>
      <NavLink to={direction.path} end>{t("directionOverview")}</NavLink>
      {direction.scenario === "pulse" ? (
        <NavLink to={`${direction.path}/employees`}>{t("directory")}</NavLink>
      ) : (
        <NavLink to={`${direction.path}/cases`}>{t("cases")}</NavLink>
      )}
      <NavLink to={`${direction.path}/surveys`}>{t("surveys")}</NavLink>
    </nav>
  );
}

export { Dashboard, DirectionPage } from "./Overview";

export function useSurveyOperations() {
  const session = useSession();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ survey, action }: { survey: Survey; action: "publish" | "close" | "delete" | "demo-responses" }) => {
      if (!session.auth) throw new Error("Session is locked");
      return request<Survey | { created: number }>(
        `/surveys/${survey.id}${action === "delete" ? "?expected_revision=" + survey.revision : "/" + action}`,
        {
          method: action === "delete" ? "DELETE" : "POST",
          csrf: session.auth.csrf_token,
          ...(action === "demo-responses"
            ? { body: { count: 12, seed: 42 } }
            : action === "publish"
              ? { body: { expected_revision: survey.revision } }
              : {}),
        }
      );
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["workspace"] });
    },
  });
}

export function SurveyCard({ survey }: { survey: Survey }) {
  const { t, i18n } = useTranslation();
  const operations = useSurveyOperations();
  const session = useSession();
  const [generated, setGenerated] = useState(false);
  const direction = directions.find((item) => item.scenario === survey.scenario);

  async function act(action: "publish" | "close" | "delete" | "demo-responses", confirmation: string) {
    if (!window.confirm(t(confirmation))) return;
    await operations.mutateAsync({ survey, action }).then(() => { if (action === "demo-responses") setGenerated(true); }).catch(() => {});
  }

  return (
    <article className={styles.surveyCard}>
      <div>
        <Status status={survey.status} />
        <h2>{survey.title}</h2>
        <p>{t(direction?.name ?? "historical")} · {t("questionCount", { count: survey.questions.length })}</p>
        <p>{t("updated")}: {new Intl.DateTimeFormat(i18n.language === "kk" ? "kk-KZ" : "ru-RU").format(new Date(survey.updated_at))}</p>
        {generated && <p role="status">{t("generated", { count: 12 })}</p>}
        {operations.error && <Failure error={operations.error} />}
      </div>
      <div className={styles.cardActions}>
        <Link
          className="button secondary"
          aria-label={`${t(editable(survey) ? "edit" : "view")}: ${survey.title}`}
          to={`/surveys/${survey.id}/${editable(survey) ? "questions" : "overview"}`}
        >
          {t(editable(survey) ? "edit" : "view")}
        </Link>
        {survey.status === "draft" && (
          <>
            {personal(survey) && <Link className="button" to={`/surveys/${survey.id}/collection`}>{t("collectionTab")}</Link>}
            {!personal(survey) && (
              <button disabled={operations.isPending || historical(survey)} onClick={() => { void act("publish", "publishConfirm"); }}>
                {t("publish")}
              </button>
            )}
            <button className="danger" disabled={operations.isPending} aria-label={`${t("deleteDraft")}: ${survey.title}`} onClick={() => { void act("delete", "deleteConfirm"); }}>
              {t("deleteDraft")}
            </button>
          </>
        )}
        {survey.status === "published" && (
          <>
            <Link className="button" to={`/surveys/${survey.id}/collection`}>{t("collectionTab")}</Link>
            {session.identity?.demo_mode && legacyReport(survey) && (
              <button className="secondary" disabled={operations.isPending || generated} onClick={() => { void act("demo-responses", "generateConfirm"); }}>
                {t("generate")}
              </button>
            )}
            <button className="secondary" disabled={operations.isPending} onClick={() => { void act("close", "closeConfirm"); }}>
              {t("closeCollection")}
            </button>
          </>
        )}
        {survey.status === "closed" && (
          <Link className="button" aria-label={`${t("report")}: ${survey.title}`} to={`/surveys/${survey.id}/results`}>
            {t("report")}
          </Link>
        )}
      </div>
    </article>
  );
}

export function SurveyList({ direction }: { direction?: Direction }) {
  const { t } = useTranslation();
  const query = useWorkspaceQuery<Survey[]>("/surveys");
  const [params, setParams] = useSearchParams();
  const search = params.get("q") ?? "";
  const status = params.get("status") ?? "";
  const scenarioFilter = direction ? direction.scenario : (params.get("scenario") ?? "");

  const rows =
    query.data?.filter(
      (survey) =>
        (!scenarioFilter || survey.scenario === scenarioFilter) &&
        (!search || survey.title.toLocaleLowerCase().includes(search.toLocaleLowerCase())) &&
        (!status || survey.status === status)
    ) ?? [];

  function filter(key: string, value: string) {
    setParams(
      (previous) => {
        const next = new URLSearchParams(previous);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true }
    );
  }

  return (
    <>
      <PageHeading
        title={t(direction?.name ?? "surveys")}
        copy={direction ? t(direction.description) : undefined}
        create={`/surveys/new${scenarioFilter ? "?scenario=" + scenarioFilter : ""}`}
      />
      {direction && <DirectionTabs direction={direction} />}

      {!direction && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", marginBottom: "20px" }}>
          <button type="button" className={scenarioFilter === "" ? "" : "secondary"} onClick={() => filter("scenario", "")}>
            {t("allSurveys")}
          </button>
          {directions.map((item) => (
            <button
              key={item.scenario}
              type="button"
              className={scenarioFilter === item.scenario ? "" : "secondary"}
              onClick={() => filter("scenario", item.scenario)}
            >
              {t(item.name)}
            </button>
          ))}
        </div>
      )}

      <div className={styles.filters}>
        <label>
          {t("search")}
          <input type="search" value={search} onChange={(event) => filter("q", event.target.value)} />
        </label>
        <label>
          {t("status")}
          <select aria-label={t("status")} value={status} onChange={(event) => filter("status", event.target.value)}>
            <option value="">{t("anyStatus")}</option>
            {(["draft", "published", "closed"] as const).map((value) => (
              <option value={value} key={value}>{t(value)}</option>
            ))}
          </select>
        </label>
      </div>

      {query.isPending ? (
        <Loading />
      ) : query.error ? (
        <Failure error={query.error} retry={() => { void query.refetch(); }} />
      ) : rows.length ? (
        <div className={styles.surveyList}>
          {rows.map((survey) => (
            <SurveyCard key={survey.id} survey={survey} />
          ))}
        </div>
      ) : search || status || (!direction && scenarioFilter) ? (
        <Empty title={t("noMatches")} description={t("noMatchesCopy")} to={direction ? `${direction.path}/surveys` : "/surveys"} action={t("reset")} />
      ) : (
        <Empty title={t("noSurveys")} description={t("noSurveysCopy")} to={`/surveys/new${direction ? "?scenario=" + direction.scenario : ""}`} action={t("newSurvey")} />
      )}
    </>
  );
}

export function NotFound() {
  const { t } = useTranslation();
  return (
    <>
      <PageHeading title={t("notFound")} />
      <Empty title="404" description={t("missingCopy")} to="/" action={t("goHome")} />
    </>
  );
}