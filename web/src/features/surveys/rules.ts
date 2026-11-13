import type { Survey } from "../../api";

export function historical(survey: Survey) {
  return survey.scenario === "retention" || survey.scenario === "department_processes";
}

export function choiceDraft(survey: Survey) {
  return survey.questions.some((q) => q.type === "single_choice" || q.type === "multiple_choice");
}

export function editable(survey: Survey) {
  return survey.status === "draft" && !historical(survey) && !choiceDraft(survey);
}

