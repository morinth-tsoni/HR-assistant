import { z } from "zod";
import type { Survey } from "../../api";

const id = z.string().min(1).max(64).regex(/^[a-zA-Z0-9_-]+$/);
const text = z.string().trim().min(1, "editorBothLanguages").max(500, "editorTextLimit");
const option = z.object({ id, text_ru: text, text_kk: text });
const question = z.object({
  id, type: z.enum(["scale", "text", "single_choice", "multiple_choice"]), text_ru: text, text_kk: text,
  required: z.boolean(), scale_min: z.number({ error: "editorBoundsError" }).int("editorBoundsError").nullable(), scale_max: z.number({ error: "editorBoundsError" }).int("editorBoundsError").nullable(), options: z.array(option).max(20, "editorOptionsLimit"),
}).superRefine((value, context) => {
  const issue = (path: string[], message: string) => context.addIssue({ code: "custom", path, message });
  if (value.type === "scale") {
    if (value.scale_min === null || value.scale_max === null || value.scale_min < 0 || value.scale_max > 10 || value.scale_max <= value.scale_min) issue(["scale_min"], "editorBoundsError");
  } else if (value.scale_min !== null || value.scale_max !== null) issue(["type"], "editorBoundsError");
  if (value.type === "single_choice" || value.type === "multiple_choice") {
    if (value.options.length < 2 || new Set(value.options.map((item) => item.id)).size !== value.options.length) issue(["options"], "editorOptionsError");
  } else if (value.options.length) issue(["options"], "editorOptionsError");
});
const optionalText = z.string().max(2000, "editorContextLimit").nullable().transform((value) => value?.trim() || null);
export const draftSchema = z.object({ title: z.string().trim().min(3, "titleError").max(120, "editorTitleLimit"), objective: optionalText, company_context: optionalText, questions: z.array(question).min(1, "editorQuestionLimit").max(40, "editorQuestionLimit") }).superRefine((value, context) => {
  if (new Set(value.questions.map((item) => item.id)).size !== value.questions.length) context.addIssue({ code: "custom", path: ["questions"], message: "editorUniqueIds" });
});
export type DraftValues = z.input<typeof draftSchema>;
export function valuesOf(survey: Survey): DraftValues { return { title: survey.title, objective: survey.objective, company_context: survey.company_context, questions: survey.questions.map((item) => ({ ...item, options: item.options ?? [] })) }; }
export function fingerprint(values: DraftValues): string { const parsed = draftSchema.safeParse(values); return JSON.stringify(parsed.success ? parsed.data : values); }
export function newId() { return `q_${crypto.randomUUID().replaceAll("-", "")}`; }
