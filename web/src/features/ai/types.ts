import type { Question } from "../../api";
import type { Analysis } from "../reports/types";

export type AIRef = { kind: "metric" | "answer"; question_id: string; response_id: string | null };
export type QuestionSuggestion = { question_id: string; text_ru: string; text_kk: string; options: { id: string; text_ru: string; text_kk: string }[]; reason: string };
export type AITheme = { title: string; interpretation: string; kind: "hypothesis"; sources: AIRef[] };
export type AIAction = { description: string; expected_result: string; sources: AIRef[] };
export type AIResult = { limitations: string[]; suggestions?: QuestionSuggestion[]; summary?: string; summary_sources?: AIRef[]; themes?: AITheme[]; suggested_actions?: AIAction[] };
export type AIJob = { id: string; survey_id: string; kind: "questions" | "analysis"; language: "ru" | "kk"; state: "queued" | "running" | "retry_wait" | "succeeded" | "failed" | "stale"; attempts: number; created_at: string; author: string; actual_model: string | null; requested_model: string; error_code: string | null; source_current: boolean; source_fingerprint: string | null; survey_revision: number; result?: AIResult | null; snapshot?: Analysis | { title: string; objective: string; company_context: string; questions: Question[] }; usage?: Record<string, number> };
export type AIStatus = { enabled: boolean; reason: string | null; model: string | null; worker_recent: boolean; can_view_jobs: boolean };
export type AICommand = { request_id: string; kind: AIJob["kind"]; language: "ru" | "kk"; expected_revision: number; source_fingerprint?: string; date_from?: string | null; date_to?: string | null };
export function aiThemeId(job: AIJob, index: number) { return `ai_${job.id.replaceAll("-", "")}_${index}`; }
