import type { Survey } from "../../api";
export const personal = (survey: Survey) => survey.collection_kind === "personal";
export const legacyReport = (survey: Survey) => !personal(survey) && survey.questions.every((question) => question.type === "scale" || question.type === "text");
