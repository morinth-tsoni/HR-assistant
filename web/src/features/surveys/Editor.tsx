import { useEffect, useState, useSyncExternalStore } from "react";
import type { FormEvent } from "react";
import { FormProvider, useFieldArray, useForm, useFormContext, useWatch } from "react-hook-form";
import type { FieldPath } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { useTranslation } from "react-i18next";
import "./editor-i18n";
import { ApiError, request } from "../../api";
import type { Auth, Question, Survey, Template } from "../../api";
import { useSession, useWorkspaceQuery } from "../../app/session";
import { DraftSession } from "./DraftSession";
import type { DraftBuffer } from "./DraftSession";
import { draftSchema, newId, valuesOf } from "./draft-schema";
import type { DraftValues } from "./draft-schema";
import { historical } from "./rules";
import AIProposals from "../ai/AIProposals";
import type { AIJob, QuestionSuggestion } from "../ai/types";
import { NavigationGuard } from "../../shared/ui/NavigationGuard";
import { QuestionFields, answerErrors } from "../../shared/ui/QuestionFields";
import type { Answers } from "../../shared/ui/QuestionFields";
import styles from "./Editor.module.css";

function FieldError({ name }: { name: FieldPath<DraftValues> }) {
  const { t } = useTranslation(); const form = useFormContext<DraftValues>(); const error = form.getFieldState(name, form.formState).error;
  return error ? <span id={`error-${name}`} className="field-error">{t(error.message ?? "editorFieldError")}</span> : null;
}
function Options({ index }: { index: number }) {
  const { t } = useTranslation(); const { register, control } = useFormContext<DraftValues>();
  const path = `questions.${index}.options` as const;
  // RHF's render key never replaces the persisted option id.
  const { fields, append, remove, move } = useFieldArray({ control, name: path, keyName: "_key" });
  return <div className="stack">{fields.map((option, position) => <div className={styles.option} key={option._key}><div className={styles.optionHead}><strong>{t("editorOption", { number: position + 1 })}</strong><div className={styles.controls}><button type="button" className="secondary" disabled={position === 0} onClick={() => move(position, position - 1)} aria-label={`${t("editorOption", { number: position + 1 })}: ${t("editorUp")}`}>↑</button><button type="button" className="secondary" disabled={position === fields.length - 1} onClick={() => move(position, position + 1)} aria-label={`${t("editorOption", { number: position + 1 })}: ${t("editorDown")}`}>↓</button><button type="button" className="danger" disabled={fields.length <= 2} onClick={() => remove(position)}>{t("editorRemoveOption", { number: position + 1 })}</button></div></div><input type="hidden" {...register(`${path}.${position}.id`)} /><div className={styles.languages}>
    <label>{t("editorOptionRu")}<input aria-label={t("editorOptionRu")} lang="ru" maxLength={500} aria-describedby={`error-${path}.${position}.text_ru`} {...register(`${path}.${position}.text_ru`)} /><FieldError name={`${path}.${position}.text_ru`} /></label>
    <label>{t("editorOptionKk")}<input aria-label={t("editorOptionKk")} lang="kk" maxLength={500} aria-describedby={`error-${path}.${position}.text_kk`} {...register(`${path}.${position}.text_kk`)} /><FieldError name={`${path}.${position}.text_kk`} /></label>
  </div></div>)}<FieldError name={path} /><div><button type="button" className="secondary" disabled={fields.length >= 20} onClick={() => append({ id: newId(), text_ru: "", text_kk: "" })}>{t("editorAddOption")}</button></div></div>;
}
function QuestionEditor({ index, count, remove, move, duplicate }: { index: number; count: number; remove: () => void; move: (to: number) => void; duplicate: () => void }) {
  const { t } = useTranslation(); const form = useFormContext<DraftValues>(); const path = `questions.${index}` as const;
  const question = useWatch({ control: form.control, name: path });
  const choices = question.type === "single_choice" || question.type === "multiple_choice";
  function changeType(type: Question["type"]) {
    const current = form.getValues(path), nextChoices = type === "single_choice" || type === "multiple_choice";
    if ((choices && !nextChoices || current.type === "scale" && type !== "scale") && !window.confirm(t("editorTypeConfirm"))) return;
    form.setValue(path, { ...current, type, options: nextChoices ? choices ? current.options : [{ id: newId(), text_ru: "", text_kk: "" }, { id: newId(), text_ru: "", text_kk: "" }] : [], scale_min: type === "scale" ? 1 : null, scale_max: type === "scale" ? 5 : null }, { shouldDirty: true, shouldValidate: true });
  }
  return <div className="panel question"><fieldset id={`edit-${question.id}`} className="question-fields stack" tabIndex={-1}><legend>{t("editorQuestion", { number: index + 1 })}</legend><div className={styles.questionHead}><strong>{t({ scale: "editorScale", text: "editorText", single_choice: "editorSingle", multiple_choice: "editorMultiple" }[question.type])}</strong><div className={styles.controls}>
    <button type="button" className="secondary" disabled={index === 0} aria-label={`${t("editorQuestion", { number: index + 1 })}: ${t("editorUp")}`} onClick={() => move(index - 1)}>{t("editorUp")} ↑</button><button type="button" className="secondary" disabled={index === count - 1} aria-label={`${t("editorQuestion", { number: index + 1 })}: ${t("editorDown")}`} onClick={() => move(index + 1)}>{t("editorDown")} ↓</button><button type="button" className="secondary" disabled={count >= 40} onClick={duplicate}>{t("editorDuplicate")}</button><button type="button" className="danger" disabled={count <= 1} onClick={() => { if (window.confirm(t("editorDeleteConfirm"))) remove(); }}>{t("editorRemove", { number: index + 1 })}</button>
  </div></div><input type="hidden" {...form.register(`${path}.id`)} /><div className={styles.languages}>
    <label>{t("editorRu")}<textarea aria-label={t("editorRu")} lang="ru" maxLength={500} aria-describedby={`error-${path}.text_ru`} {...form.register(`${path}.text_ru`)} /><FieldError name={`${path}.text_ru`} /></label>
    <label>{t("editorKk")}<textarea aria-label={t("editorKk")} lang="kk" maxLength={500} aria-describedby={`error-${path}.text_kk`} {...form.register(`${path}.text_kk`)} /><FieldError name={`${path}.text_kk`} /></label>
  </div><div className={styles.settings}><label>{t("editorType")}<select aria-label={t("editorType")} value={question.type} onChange={(event) => changeType(event.target.value as Question["type"])}>{[["scale", "editorScale"], ["single_choice", "editorSingle"], ["multiple_choice", "editorMultiple"], ["text", "editorText"]].map(([value, label]) => <option value={value} key={value}>{t(label)}</option>)}</select></label><label className="checkbox"><input type="checkbox" {...form.register(`${path}.required`)} />{t("editorRequired")}</label></div>
    {question.type === "scale" && <div className="scale-fields"><label>{t("editorMin")}<input aria-label={t("editorMin")} type="number" min={0} max={9} step={1} {...form.register(`${path}.scale_min`, { setValueAs: (value: string | number | null) => value === "" || value === null ? null : Number(value) })} /><FieldError name={`${path}.scale_min`} /></label><label>{t("editorMax")}<input aria-label={t("editorMax")} type="number" min={1} max={10} step={1} {...form.register(`${path}.scale_max`, { setValueAs: (value: string | number | null) => value === "" || value === null ? null : Number(value) })} /><FieldError name={`${path}.scale_max`} /></label></div>}
    {choices && <Options key={`${question.id}:${index}`} index={index} />}
  </fieldset></div>;
}
function Snapshot({ values, heading }: { values: DraftValues; heading: string }) {
  const { t } = useTranslation(); return <section className={styles.version} tabIndex={0}><h3>{heading}</h3><strong>{values.title}</strong><p>{values.objective}</p><p>{values.company_context}</p><ol>{values.questions.map((question) => <li key={question.id}><strong>{question.text_ru}</strong><p lang="kk">{question.text_kk}</p><p>{t({ scale: "editorScale", text: "editorText", single_choice: "editorSingle", multiple_choice: "editorMultiple" }[question.type])} · {t(question.required ? "editorRequired" : "optional")}{question.type === "scale" ? ` · ${question.scale_min}–${question.scale_max}` : ""}</p>{question.options.length > 0 && <ul>{question.options.map((option) => <li key={option.id}>{option.text_ru} / {option.text_kk}</li>)}</ul>}</li>)}</ol></section>;
}
function Preview({ values }: { values: DraftValues }) {
  const { t, i18n } = useTranslation(); const [language, setLanguage] = useState<"ru" | "kk">(i18n.language === "kk" ? "kk" : "ru"); const [answers, setAnswers] = useState<Answers>({}); const [errors, setErrors] = useState<Record<string, string>>({}); const [done, setDone] = useState(false);
  function submit(event: FormEvent) { event.preventDefault(); const next = answerErrors(values.questions, answers, language); setErrors(next); setDone(Object.keys(next).length === 0); if (Object.keys(next).length) document.getElementById(`preview-${Object.keys(next)[0]}`)?.focus(); }
  return <aside className={styles.preview} aria-label={t("editorPreview")}><div className={styles.previewToolbar}><h2>{t("editorPreview")}</h2><div className="language-switch" aria-label="Язык предпросмотра / Алдын ала қарау тілі">{["ru", "kk"].map((value) => <button type="button" key={value} aria-pressed={language === value} className="language-button" onClick={() => { setLanguage(value as "ru" | "kk"); setErrors({}); setDone(false); }}>{value === "ru" ? "RU" : "KZ"}</button>)}</div></div><div className="notice">{t("editorPreviewNote")}</div><section className="panel"><h3>{values.title}</h3>{values.objective && <p>{values.objective}</p>}</section>{!draftSchema.safeParse(values).success && <p className="error" role="alert">{t("editorPreviewInvalid")}</p>}
    <form className="stack" onSubmit={submit} noValidate lang={language}><QuestionFields prefix="preview" questions={values.questions} answers={answers} onChange={(next) => { setAnswers(next); setDone(false); }} language={language} errors={errors} />{Object.keys(errors).length > 0 && <p role="alert" className="error">{t("editorPreviewError")}</p>}{done && <p className="success-note" role="status">{t("editorPreviewDone")}</p>}<div><button disabled={!draftSchema.safeParse(values).success}>{t("editorPreviewSubmit")}</button></div></form>
  </aside>;
}

export default function Editor({ survey, latest }: { survey: Survey; latest?: Survey }) {
  const { t, i18n } = useTranslation(); const context = useSession(), client = useQueryClient(); const [params, setParams] = useSearchParams(); const preview = params.get("preview") === "1";
  const templates = useWorkspaceQuery<Template[]>("/surveys/templates", !!survey.template_id);
  const selectedTemplate = templates.data?.find((item) => item.id === survey.template_id);
  const owner = context.identity!.user.id, bufferKey = `survey:${owner}:${survey.id}`;
  const [session] = useState(() => new DraftSession(survey, {
    save: (values, revision) => { const auth = client.getQueryData<Auth | null>(["session"]); if (!auth || auth.user.id !== owner) return Promise.reject(new ApiError(401, "Authentication required")); return request<Survey>(`/surveys/${survey.id}`, { method: "PATCH", csrf: auth.csrf_token, body: { ...values, expected_revision: revision } }); },
    load: () => request<Survey>(`/surveys/${survey.id}`),
    saved: (saved) => { if (client.getQueryData<Auth | null>(["session"])?.user.id !== owner) return; client.setQueryData(["workspace", owner, `/surveys/${survey.id}`], saved); void client.invalidateQueries({ queryKey: ["workspace", owner, "/surveys"] }); },
  }, context.buffers.get(bufferKey) as DraftBuffer | undefined));
  const state = useSyncExternalStore(session.subscribe, session.getSnapshot);
  const form = useForm<DraftValues>({ defaultValues: state.values, resolver: zodResolver(draftSchema), mode: "onChange" });
  const { fields, append, remove, move, insert } = useFieldArray({ control: form.control, name: "questions", keyName: "_key" });
  const readOnly = state.base.status !== "draft" || historical(state.base);
  useEffect(() => { session.setActive(!!context.auth); return () => session.setActive(false); }, [session, !!context.auth]);
  useEffect(() => { if (latest) session.observe(latest); }, [latest, session]);
  useEffect(() => { if (state.reset) form.reset(state.values); }, [state.reset, form]);
  useEffect(() => { const subscription = form.watch(() => session.edit(form.getValues())); return () => subscription.unsubscribe(); }, [form, session]);
  useEffect(() => { if (state.dirty || state.inFlight) context.buffers.set(bufferKey, session.buffer()); else context.buffers.delete(bufferKey); }, [state, bufferKey, context.buffers, session]);
  useEffect(() => { if (state.error instanceof ApiError && state.error.issues) for (const issue of state.error.issues) { const path = issue.loc.filter((part) => part !== "body").join("."); form.setError(path as FieldPath<DraftValues>, { type: "server", message: "editorFieldError" }); } }, [state.error, form]);
  async function saveNow() { if (!await form.trigger(undefined, { shouldFocus: true })) return false; if (state.phase === "error") await session.retry(); return session.saveAll(); }
  function applySuggestions(suggestions: QuestionSuggestion[], job: AIJob) {
    const values = form.getValues(), original = job.snapshot as { objective: string; company_context: string; questions: Question[] };
    const structure = (q: Question) => JSON.stringify({ id: q.id, type: q.type, required: q.required, min: q.scale_min, max: q.scale_max, options: (q.options ?? []).map((item) => item.id).sort() });
    if (session.getSnapshot().base.revision !== job.survey_revision || (values.objective ?? "") !== original.objective || (values.company_context ?? "") !== original.company_context || suggestions.some((item) => { const current = values.questions.find((q) => q.id === item.question_id), base = original.questions.find((q) => q.id === item.question_id); return !current || !base || structure(current) !== structure(base); })) { window.alert(t("aiStructureChanged")); return false; }
    form.setValue("questions", values.questions.map((q) => { const proposed = suggestions.find((item) => item.question_id === q.id); return proposed ? { ...q, text_ru: proposed.text_ru, text_kk: proposed.text_kk, options: q.options.map((option) => ({ ...option, ...proposed.options.find((item) => item.id === option.id)! })) } : q; }), { shouldDirty: true, shouldValidate: true });
    return true;
  }
  const phaseKey = { saved: "editorSaved", pending: "editorPending", invalid: "editorInvalid", saving: "editorSaving", error: "editorError", conflict: "editorConflict", locked: "editorLocked" }[state.phase];
  return <FormProvider {...form}><NavigationGuard dirty={state.dirty || state.inFlight} saving={state.inFlight} onDiscard={() => session.discard()} onSave={saveNow} />
    <div className={styles.toolbar}><div className={`${styles.saveState} ${state.phase === "saved" ? styles.stateSaved : state.phase === "conflict" ? styles.stateConflict : state.phase === "error" || state.phase === "invalid" ? styles.stateError : ""}`} role="status"><strong>{t(phaseKey)}</strong><small>{t("editorVersion", { revision: state.base.revision })}</small></div><div className="actions">{!readOnly && <button className="secondary" type="button" disabled={state.inFlight || !context.auth || state.phase === "conflict"} onClick={() => { void saveNow(); }}>{t("editorSave")}</button>}<button type="button" className="secondary" onClick={() => setParams((current) => { const next = new URLSearchParams(current); if (preview) next.delete("preview"); else next.set("preview", "1"); return next; })}>{t(preview ? "editorBack" : "editorPreview")}</button></div></div>
    {(state.phase === "error" || state.phase === "locked") && <div className="error" role="alert"><p>{t(phaseKey)}</p><button type="button" className="secondary" disabled={state.inFlight || !context.auth} onClick={() => { void session.retry(); }}>{t("retry")}</button></div>}
    {state.phase === "conflict" && <section className={styles.comparison} role="alert"><h2>{t("editorConflict")}</h2><p>{t("editorConflictCopy")}</p>{state.remote ? <><div className={styles.versions}><Snapshot values={state.values} heading={t("editorLocal")} /><Snapshot values={valuesOf(state.remote)} heading={`${t("editorRemote")} · ${state.remote.revision}`} /></div>{state.remote.status !== "draft" && <p>{t("editorPublishedConflict")}</p>}<div className="actions"><button className="secondary" disabled={state.inFlight} onClick={() => { if (window.confirm(t("editorRemoteConfirm"))) session.useRemote(); }}>{t("editorUseRemote")}</button><button disabled={state.inFlight || state.remote.status !== "draft" || !context.auth} onClick={() => { if (window.confirm(t("editorMineConfirm"))) void session.useMine(); }}>{t("editorUseMine")}</button></div></> : <p>{t("editorRemoteMissing")}</p>}<button className="link-button" type="button" disabled={state.inFlight} onClick={() => { void session.retry(); }}>{t("editorCompare")}</button></section>}
    {readOnly && <p className="notice">{t(historical(state.base) ? "editorHistory" : "editorFrozen")}</p>}
    {!preview && !historical(state.base) && <AIProposals survey={state.base} kind="questions" currentQuestions={state.values.questions} disabled={readOnly || state.inFlight || state.phase === "conflict"} beforeStart={async () => await saveNow() ? session.getSnapshot().base : null} onQuestions={applySuggestions} />}
    {preview ? <Preview values={state.values} /> : <div className={styles.layout}><form className={styles.form} noValidate onSubmit={form.handleSubmit(() => { void saveNow(); })}><h2>{t(readOnly ? "editorReadOnly" : "editorHeading")}</h2><fieldset className="stack editor-fields" disabled={readOnly || !context.auth}><section className="panel stack"><h3>{t("editorBasics")}</h3>
      <label>{t("title")}<input aria-label={t("title")} maxLength={120} aria-describedby="error-title" {...form.register("title")} /><FieldError name="title" /></label><label>{t("objective")}<textarea aria-label={t("objective")} maxLength={2000} {...form.register("objective")} /><FieldError name="objective" /></label><label>{t("context")}<textarea aria-label={t("context")} maxLength={2000} {...form.register("company_context")} /><FieldError name="company_context" /></label></section>
      {fields.map((question, index) => <QuestionEditor key={question._key} index={index} count={fields.length} remove={() => remove(index)} move={(to) => { move(index, to); requestAnimationFrame(() => document.getElementById(`edit-${question.id}`)?.focus()); }} duplicate={() => { const current = form.getValues(`questions.${index}`); insert(index + 1, { ...current, id: newId(), options: current.options.map((option) => ({ ...option, id: newId() })) }); }} />)}<FieldError name="questions" /><div><button className="secondary" type="button" disabled={fields.length >= 40} onClick={() => append({ id: newId(), type: "text", text_ru: "", text_kk: "", required: true, options: [], scale_min: null, scale_max: null })}>{t("editorAdd")}</button></div>
    </fieldset></form><aside className={styles.note}><h3>{t("editorQuestions")}</h3><p>{t("editorAutosave")}</p><p>{t("translationReview")}</p><p>{t("editorManual")}</p>{selectedTemplate && <p>{t("editorTemplate")}: {i18n.language === "kk" ? selectedTemplate.title_kk : selectedTemplate.title_ru} · {t("editorVersion", { revision: state.base.template_version })}</p>}</aside></div>}
  </FormProvider>;
}
