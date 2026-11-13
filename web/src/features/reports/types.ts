import type { Question } from "../../api";
export type Source = { response_id: string; question_id: string };
export type Evidence = Source & { value: unknown; state: "valid" | "missing" | "invalid"; language: string; submitted_at: string; ordinal: number; case_id: string | null; person_name: string | null };
export type Theme = { id: string; title: string; description: string; sources: Source[]; source_count?: number; comment_count?: number; response_count?: number; case_count?: number | null };
export type Period = { date_from: string | null; date_to: string | null; timezone: string };
export type Analysis = { survey_id: string; title: string; survey_status: string; collection_kind: "personal" | "common"; method_version: string; period: Period; generated_at: string; fingerprint: string; total_responses: number; excluded_count: number; case_count: number | null; minimum_group_size: number; status: string; source_access: boolean; evidence: Evidence[]; legacy_themes: { title: string; sources: Source[] }[]; questions: { question: Question; valid_count: number; missing_count: number; invalid_count: number; status: string; mean: number | null; distribution: { value: number; count: number; percent: number }[] | null; choice_distribution: { option_id: string; count: number; percent: number }[] | null; selection_count: number | null }[] };
export type VersionHeader = { id: string; revision: number; created_at: string; created_by_id: string; author: string; fingerprint: string; period: Period };
export type Version = VersionHeader & { summary: string; themes: Theme[]; snapshot: Analysis };
export function cleanTheme(theme: Theme): Theme { return { id: theme.id, title: theme.title, description: theme.description, sources: theme.sources }; }
