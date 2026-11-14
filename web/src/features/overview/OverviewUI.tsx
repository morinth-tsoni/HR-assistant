import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import type { Meta, Metric } from "./types";
import "./i18n";
import styles from "./Overview.module.css";

export function periodQuery(params: URLSearchParams) { return new URLSearchParams(Object.fromEntries(["date_from", "date_to"].filter((key) => params.get(key)).map((key) => [key, params.get(key)!]))).toString(); }
export function PeriodFilter() {
 const [params, setParams] = useSearchParams();
 return <PeriodForm key={periodQuery(params)} from={params.get("date_from") ?? ""} to={params.get("date_to") ?? ""} apply={(from, to) => { const next = new URLSearchParams(params); for (const [key, value] of [["date_from", from], ["date_to", to]]) { if (value) next.set(key, value); else next.delete(key); } setParams(next); }} />;
}
function PeriodForm({ from, to, apply }: { from: string; to: string; apply: (from: string, to: string) => void }) {
 const { t } = useTranslation(); const [start, setStart] = useState(from), [end, setEnd] = useState(to), [invalid, setInvalid] = useState(false);
 return <form className={styles.filter} onSubmit={(event) => { event.preventDefault(); if (start && end && start > end) { setInvalid(true); return; } setInvalid(false); apply(start, end); }}><label>{t("ovFrom")}<input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></label><label>{t("ovTo")}<input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></label><button>{t("ovApply")}</button><button className="secondary" type="button" onClick={() => apply("", "")}>{t("ovAll")}</button>{invalid && <p role="alert" className="error">{t("ovBadPeriod")}</p>}</form>;
}
export function OverviewMeta({ data }: { data: Meta }) {
 const { t, i18n } = useTranslation(); return <div className={styles.meta}><p>{t("ovPeriod")}: {data.period.date_from || "…"} — {data.period.date_to || "…"}{!data.period.date_from && !data.period.date_to && ` · ${t("ovAll")}`}</p><p>{data.method_version} · {t("ovCalculated")}: {new Intl.DateTimeFormat(i18n.language === "kk" ? "kk-KZ" : "ru-RU", { dateStyle: "short", timeStyle: "short", timeZone: "UTC" }).format(new Date(data.generated_at))} UTC</p></div>;
}
export function MetricValue({ metric }: { metric: Metric }) {
 const { t, i18n } = useTranslation(); const kk = i18n.language === "kk", question = metric.question;
 return <div className="stack"><p className={styles.base}>{t("ovValid")}: <strong>{metric.valid_count}</strong> · {t("ovMissing")}: {metric.missing_count} · {t("ovInvalid")}: {metric.invalid_count}</p>{metric.mean !== null && <p className={styles.mean}>{t("ovMean")}: <strong>{metric.mean}</strong><small> / {question.scale_min}–{question.scale_max}</small></p>}
 {metric.status === "ready" ? question.type === "text" ? <p className="optional">{t("ovText")}</p> : <ul className={styles.bars}>{(metric.distribution ?? metric.choice_distribution ?? []).map((row) => { const option = "option_id" in row ? question.options?.find((o) => o.id === row.option_id) : null; const label = "value" in row ? String(row.value) : option ? kk ? option.text_kk : option.text_ru : row.option_id; return <li key={label}><div><span>{label}</span><strong>{row.count} · {row.percent}%</strong></div><span aria-hidden="true" className={styles.track}><span style={{ width: `${row.percent}%` }} /></span></li>; })}</ul> : <p className="optional">{t(question.type === "text" ? "ovText" : "ovSmall")}</p>}{question.type === "multiple_choice" && <p className="optional">{t("ovMulti")}</p>}</div>;
}
export function SourceSurvey({ id, title, search = "" }: { id: string; title: string; search?: string }) { return <Link to={`/surveys/${id}/results${search}`}>{title} →</Link>; }
