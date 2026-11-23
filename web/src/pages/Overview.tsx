import { useState } from "react";
import type { ShowcaseData } from "../features/demo/Showcase";
import { Link, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import { useSession, useWorkspaceQuery } from "../app/session";
import type { Direction } from "../features/surveys/directions";
import { Empty, Failure, Loading, Status } from "../shared/ui/States";
import { Icon } from "../shared/ui/Icon";
import { PageHeading, DirectionTabs } from "./Workspace";
import { OverviewMeta, PeriodFilter, MetricValue, periodQuery, SourceSurvey } from "../features/overview/OverviewUI";
import type { DirectionData, Meta, Overview } from "../features/overview/types";
import { directions } from "../features/surveys/directions";
import { editable } from "../features/surveys/rules";
import type { ActionPage } from "../features/actions/types";
import type { Survey } from "../api";
import styles from "./Workspace.module.css";
import ui from "../features/overview/Overview.module.css";

function CountStats({ data }: { data: DirectionData }) {
  const { t } = useTranslation();
  return (
    <div className={ui.stats}>
      <div className={ui.stat}><strong>{data.response_count}</strong><span>{t("ovResponses")}</span></div>
      {data.case_count !== null && <div className={ui.stat}><strong>{data.case_count}</strong><span>{t("ovCases")}</span></div>}
      <div className={ui.stat}><strong>{data.active_count}</strong><span>{t("ovActive")}</span></div>
    </div>
  );
}

function cleanDisplayTitle(title: string, isDemo: boolean, isKk: boolean): string {
  if (!isDemo) return title;
  const map: Record<string, { ru: string; kk: string }> = {
    "Керуен Лаб · первая неделя": { ru: "Адаптация после первой недели", kk: "Алғашқы аптадағы бейімделу" },
    "Керуен Лаб · повторная проверка старта": { ru: "Адаптация после первой недели — повторный опрос", kk: "Алғашқы аптадағы бейімделу — қайталама сауалнама" },
    "Керуен Лаб · первый месяц: сбор открыт": { ru: "Адаптация после первого месяца", kk: "Бірінші айдағы бейімделу" },
    "Керуен Лаб · пульс: первая волна": { ru: "Нагрузка в команде — первый опрос", kk: "Команда жүктемесі — алғашқы сауалнама" },
    "Керуен Лаб · пульс: повторная волна": { ru: "Нагрузка в команде — повторный опрос", kk: "Команда жүктемесі — қайталама сауалнама" },
    "Керуен Лаб · пульс: ответьте сами": { ru: "Как команда оценивает нагрузку", kk: "Команда жұмыс жүктемесін қалай бағалайды" },
    "Керуен Лаб · другой вопрос: проверить сравнение": { ru: "Нагрузка в команде — обновлённые вопросы", kk: "Команда жүктемесі — жаңартылған сұрақтар" },
    "Керуен Лаб · причины ухода: ранний период": { ru: "Причины ухода — первый опрос", kk: "Кету себептері — алғашқы сауалнама" },
    "Керуен Лаб · причины ухода: последний период": { ru: "Причины ухода — повторный опрос", kk: "Кету себептері — қайталама сауалнама" },
    "Керуен Лаб · беседа об уходе: сбор открыт": { ru: "Интервью при увольнении", kk: "Жұмыстан кету сұхбаты" },
  };
  const found = map[title];
  return found ? (isKk ? found.kk : found.ru) : title;
}

function formatDate(iso: string | null | undefined, isKk: boolean): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return null;
  return new Intl.DateTimeFormat(isKk ? "kk-KZ" : "ru-RU", { day: "2-digit", month: "short", year: "numeric" }).format(parsed);
}

export function Dashboard() {
  const session = useSession();
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const demo = !!session.identity?.demo_mode;
  const [status, setStatus] = useState<Survey["status"]>("published");
  const overview = useWorkspaceQuery<Overview>("/overview");
  const surveys = useWorkspaceQuery<Survey[]>("/surveys");
  const showcase = useWorkspaceQuery<ShowcaseData>("/demo/showcase", demo);
  const planned = useWorkspaceQuery<ActionPage>("/actions?status=planned&limit=1");
  const ongoing = useWorkspaceQuery<ActionPage>("/actions?status=in_progress&limit=1");
  const stats = overview.error ? undefined : overview.data;
  const surveyRows = surveys.error ? undefined : surveys.data;
  const counts = new Map(stats?.directions.flatMap(d => d.surveys.map(s => [s.id, s.response_count] as const)));
  const openTasks = planned.data && ongoing.data && !planned.error && !ongoing.error
    ? planned.data.total + ongoing.data.total : undefined;
  const allTime = isKk ? "Барлық уақыт" : "За всё время";
  const metrics = [
    { label: isKk ? "Барлық сауалнамалар" : "Всего опросов", value: surveyRows?.length, context: allTime },
    { label: isKk ? "Белсенді сауалнамалар" : "Активных опросов", value: surveyRows?.filter(s => s.status === "published").length, context: isKk ? "Жауап қабылдануда" : "Сейчас собирают ответы" },
    { label: isKk ? "Алынған жауаптар" : "Получено ответов", value: stats?.directions.reduce((sum, d) => sum + d.response_count, 0), context: allTime },
    { label: isKk ? "Ашық HR тапсырмалары" : "Открытых задач HR", value: openTasks, context: isKk ? "Жоспарда және жұмыста" : "В планах и в работе" },
  ];
  const directionTitle = (scenario: string) => scenario === "exit"
    ? (isKk ? "Қызметкерлердің кетуі" : "Уход сотрудников")
    : t(directions.find(d => d.scenario === scenario)?.name ?? "historical");
  const example = showcase.data?.installed ? showcase.data : null;
  const recent = (surveys.data ?? []).filter((s) => s.status === status)
    .sort((a, b) => Date.parse(b.closed_at ?? b.updated_at) - Date.parse(a.closed_at ?? a.updated_at)).slice(0, 5);
  const tabs = { published: "collecting", draft: "drafts", closed: "completed" } as const;
  const tones = { blue: ui.pillarBlue, violet: ui.pillarGreen, sand: ui.pillarOrange };
  const signalLabels = {
    overdue_action: isKk ? "Тапсырманың мерзімі өтті" : "Просрочена задача",
    review_pending: isKk ? "Жауаптарды талдау керек" : "Разобрать ответы",
    effect_pending: isKk ? "Нәтижені бағалау керек" : "Проверить результат задачи",
  };

  return (
    <div className={ui.dashboard}>
      <header className={ui.hero}>
        <div className={ui.heroCopy}>
          {example && <small className={ui.company}>{isKk ? example.company_kk : example.company_ru}</small>}
          <h1 tabIndex={-1}>{isKk ? "HR Feedback жүйесіне қош келдіңіз" : "Добро пожаловать в HR Feedback"}</h1>
          <p>{isKk ? "Жаңа қызметкерлердің қалай бейімделетінін, команданы не толғандыратынын және адамдардың неге кететінін біліңіз." : "Здесь видно, как проходит адаптация новичков, что волнует команду и почему сотрудники уходят."}</p>
        </div>
        <div className={ui.heroActions}>
          <Link className="button" to="/surveys/new"><Icon name="plus" size={18} />{t("newSurvey")}</Link>
          <Link className="button secondary" to="/surveys?status=closed">{isKk ? "Нәтижелерді көру" : "Посмотреть результаты"}</Link>
        </div>
      </header>
      <nav className={ui.pillars} aria-label={t("chooseDirection")}>
        {directions.map((d) => {
          const data = stats?.directions.find(row => row.scenario === d.scenario);
          const value = d.scenario === "onboarding" ? data?.workspace_case_count
            : d.scenario === "pulse" ? data?.active_count : data?.response_count;
          const label = d.scenario === "onboarding" ? (isKk ? "Қызметкер карточкалары" : "Карточек новичков")
            : d.scenario === "pulse" ? (isKk ? "Белсенді сауалнамалар" : "Активных опросов")
            : (isKk ? "Кету туралы жауаптар" : "Ответов об уходе");
          return <Link key={d.path} to={d.path} className={`${ui.pillar} ${tones[d.color as keyof typeof tones]}`}>
            <div className={ui.directionHeading}>
              <span className={ui.pillarIcon}><Icon name={d.name} size={20} /></span>
              <h2>{directionTitle(d.scenario)}</h2>
            </div>
            <p>{t(d.description)}</p>
            <div className={ui.pillarFooter}>
              <span>{value != null && <>{label}: <b>{value}</b></>}</span>
              <span>{isKk ? "Ашу" : "Открыть"} →</span>
            </div>
          </Link>;
        })}
      </nav>
      <section className={ui.kpiPanel} aria-label={isKk ? "Негізгі көрсеткіштер" : "Обзор показателей"}>
        <div className={ui.kpiGrid}>
          {metrics.map(m => <div key={m.label} className={ui.kpiItem}>
            <span className={ui.kpiLabel}>{m.label}</span>
            <strong className={ui.kpiValue}>{m.value ?? "—"}</strong>
            <span className={ui.kpiSub}>{m.context}</span>
          </div>)}
        </div>
        {(planned.error || ongoing.error) && <Failure error={planned.error ?? ongoing.error} retry={() => { void planned.refetch(); void ongoing.refetch(); }} />}
      </section>
      <div className={ui.mainGrid}>
        <section className={ui.panelCard}>
          <div className={ui.panelHeader}><h2>{isKk ? "Назар аударуды қажет етеді" : "Что требует внимания"}</h2><Link to="/actions" className={ui.panelLink}>{t("actions")} →</Link></div>
          {overview.isPending ? <Loading /> : overview.error ? <Failure error={overview.error} retry={() => void overview.refetch()} /> :
            overview.data?.signals.length ? <div className={ui.itemStack}>
              {overview.data.signals.slice(0, 5).map((signal) => (
                <Link key={signal.kind + signal.id} className={ui.itemRow} to={signal.href}>
                  <div className={ui.itemTop}><span className={signal.kind === "overdue_action" ? ui.tagAttention : ui.tagCheck}>{signalLabels[signal.kind]}</span></div>
                  <strong className={ui.itemTitle}>{cleanDisplayTitle(signal.title, demo, isKk)}</strong>
                  <div className={ui.itemMeta}>
                    <span>{directionTitle(signal.scenario)}</span>
                    {signal.response_count != null && <span>{isKk ? "Жауаптар" : "Ответов"}: {signal.response_count}</span>}
                    {signal.kind === "effect_pending" && <span>{isKk ? "Тапсырма орындалды, нәтиже бағаланбаған" : "Задача выполнена, результат ещё не оценён"}</span>}
                    {signal.due_date && <span className={ui.emptyNote}>{isKk ? "Мерзімі" : "Срок"} · {formatDate(signal.due_date, isKk)}</span>}
                  </div>
                </Link>
              ))}
            </div> : <p className={ui.emptyNote}>{isKk ? "Қазір тексеруді қажет ететін тапсырмалар жоқ." : "Сейчас ничего не требует проверки."}</p>}
        </section>
        <section className={ui.panelCard}>
          <div className={ui.panelHeader}>
            <h2>{t("currentWork")}</h2>
            <Link to="/surveys" className={ui.panelLink}>{t("allSurveys")} →</Link>
          </div>
          <div className={ui.statusFilters} role="group" aria-label={t("status")}>
            {(["published", "draft", "closed"] as const).map((value) => (
              <button key={value} type="button" aria-pressed={status === value}
                className={`${ui.segmentBtn} ${status === value ? ui.segmentBtnActive : ""}`}
                onClick={() => setStatus(value)}>{t(tabs[value])}</button>
            ))}
          </div>
          {surveys.isPending ? <Loading /> : surveys.error ? <Failure error={surveys.error} retry={() => void surveys.refetch()} /> :
            recent.length ? <div className={ui.itemStack}>{recent.map((s) => {
              const section = s.status === "closed" ? "results" : s.status === "published" ? "collection" : editable(s) ? "questions" : "overview";
              const responseCount = counts.get(s.id);
              return <Link key={s.id} to={`/surveys/${s.id}/${section}`} className={ui.itemRow}>
                <div className={ui.surveyHeading}><strong className={ui.itemTitle}>{cleanDisplayTitle(s.title, demo, isKk)}</strong><Status status={s.status} /></div>
                <div className={ui.itemMeta}>
                  <span>{directionTitle(s.scenario)}</span>
                  <span>{t("questionCount", { count: s.questions.length })}</span>
                  {responseCount != null && s.status !== "draft" && <span>{isKk ? "Жауаптар" : "Ответов"}: {responseCount}</span>}
                  {s.status === "closed" && s.closed_at && <span>{t("closed")} · {formatDate(s.closed_at, isKk)}</span>}
                  {s.status === "draft" && <span>{t("updated")} · {formatDate(s.updated_at, isKk)}</span>}
                </div>
              </Link>;
            })}</div> : <p className={ui.emptyNote}>{{
              draft: isKk ? "Әзірге жобалар жоқ." : "Черновиков пока нет.",
              published: isKk ? "Қазір ашық сауалнамалар жоқ." : "Сейчас нет активных опросов.",
              closed: isKk ? "Әзірге аяқталған сауалнамалар жоқ." : "Завершённых опросов пока нет.",
            }[status]}</p>}
        </section>
      </div>
      {example?.public_form && <Link className={ui.panelLink} to={example.public_form} target="_blank" rel="noopener">
        {isKk ? "Қызметкер сауалнамасының үлгісі" : "Пример анкеты сотрудника"} ↗
      </Link>}
    </div>
  );
}

export function DirectionPage({ direction }: { direction: Direction }) {
  const { t, i18n } = useTranslation();
  const isKk = i18n.language === "kk";
  const [params] = useSearchParams();
  const search = periodQuery(params);
  const suffix = search ? "?" + search : "";
  const query = useWorkspaceQuery<Meta & { direction: DirectionData }>(`/overview/${direction.scenario}${suffix}`);
  const data = query.data?.direction;

  return (
    <>
      <PageHeading title={t(direction.name)} copy={t(direction.description)} create={`/surveys/new?scenario=${direction.scenario}`} />
      <DirectionTabs direction={direction} />

      <PeriodFilter />
      {query.isPending ? <Loading /> : query.error || !data ? <Failure error={query.error} retry={() => { void query.refetch(); }} /> : (
        <>
          <OverviewMeta data={query.data!} />
          <CountStats data={data} />
          <section className={ui.section}>
            <h2>{direction.scenario === "exit" ? (isKk ? "Кетудің негізгі себептері" : "Главные причины ухода") : t("ovThemes")}</h2>
            {data.themes.length ? (
              <div className={ui.metricGrid}>
                {data.themes.map((theme) => (
                  <article className={ui.theme} key={`${theme.survey_id}:${theme.id}`}>
                    <h3>{theme.title}</h3>
                    {theme.description && <p className="source-value">{theme.description}</p>}
                    <p style={{ fontSize: "0.78rem", color: "var(--muted)" }}>{theme.survey_title}</p>
                    <Link to={theme.href}>{t("ovSource")} →</Link>
                  </article>
                ))}
              </div>
            ) : (
              <p className="optional">{t("ovNoThemes")}</p>
            )}
          </section>
          <section className={ui.section}>
            <h2>{t("ovMetrics")}</h2>
            {data.metrics.length ? (
              <div className={ui.history}>
                {Array.from(new Set(data.metrics.map((m) => m.survey_ids.join(":")))).map((group, groupIndex) => {
                  const metrics = data.metrics.filter((m) => m.survey_ids.join(":") === group);
                  return (
                    <details className={ui.metric} key={group} open={groupIndex === 0}>
                      <summary>{metrics[0].survey_titles.join(" · ")}</summary>
                      <div className={ui.metricGrid}>
                        {metrics.map((metric, index) => (
                          <article className={ui.metric} key={`${metric.question.id}:${index}`}>
                            <h3>{isKk ? metric.question.text_kk : metric.question.text_ru}</h3>
                            <MetricValue metric={metric} />
                            <details>
                              <summary>{t("ovSource")}</summary>
                              <ul>{metric.survey_ids.map((id, i) => <li key={id}><SourceSurvey id={id} title={metric.survey_titles[i]} search={suffix} /></li>)}</ul>
                              {metric.sources.length > 0 && <ul>{metric.sources.map((source, idx) => <li key={source.response_id}><Link to={`/surveys/${source.survey_id}/responses/${source.response_id}`}>{t("ovResponses")} {idx + 1} →</Link></li>)}</ul>}
                            </details>
                          </article>
                        ))}
                      </div>
                    </details>
                  );
                })}
              </div>
            ) : (
              <Empty title={t("ovNoMetrics")} description={t("ovStart")} to={`${direction.path}/surveys`} action={t("goSurveys")} />
            )}
          </section>
          <section className={`${styles.box} ${ui.section}`}>
            <div className={styles.boxHead}><h2>{t("ovSurveyHistory")}</h2><Link to={`${direction.path}/surveys`}>{t("allSurveys")}</Link></div>
            <ul className={styles.recent}>
              {data.surveys.slice(0, 10).map((survey) => (
                <li key={survey.id}>
                  <Link to={`/surveys/${survey.id}/${survey.series_id ? "overview" : survey.status === "draft" ? "questions" : "results"}`}>
                    <span>{survey.title}<small>{t("ovResponses")}: {survey.response_count}</small></span>
                    <Status status={survey.status} />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </>
  );
}