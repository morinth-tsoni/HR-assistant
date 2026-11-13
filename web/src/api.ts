export type Scenario = "onboarding" | "retention" | "pulse" | "department_processes" | "exit";

export type Question = {
  id: string;
  type: "scale" | "text" | "single_choice" | "multiple_choice";
  options?: { id: string; text_ru: string; text_kk: string }[];
  text_ru: string;
  text_kk: string;
  required: boolean;
  scale_min: number | null;
  scale_max: number | null;
};

export type Template = {
  id?: string | null;
  version?: number;
  scenario: Scenario;
  title_ru: string;
  title_kk: string;
  description_ru: string;
  description_kk: string;
  translations_need_review: boolean;
  questions: Question[];
};

export type Survey = {
  id: string;
  revision: number;
  template_id?: string | null;
  template_version?: number | null;
  collection_kind?: "common" | "personal";
  participation_notice?: { kind: string; notice_ru: string; notice_kk: string } | null;
  created_by_id: string;
  title: string;
  scenario: Scenario;
  objective: string | null;
  company_context: string | null;
  status: "draft" | "published" | "closed";
  questions: Question[];
  created_at: string;
  updated_at: string;
  public_token: string | null;
  published_at: string | null;
  closed_at: string | null;
};

export type PublicSurvey = {
  title: string;
  objective: string | null;
  questions: Question[];
  collection_mode: "synthetic";
  participation?: { kind: "common" | "personal"; notice_ru: string; notice_kk: string };
  person_name?: string | null;
};

export type Invitation = { id: string; case_id: string; survey_id: string; link_revision: number; issued: boolean; status: "pending" | "issued" | "expired" | "revoked" | "completed" | "closed"; person_name?: string; person_name_snapshot: string | null; response_id: string | null; survey_title: string; survey_status: string; expires_at: string | null; revoked_at: string | null; completed_at: string | null };
export type CaseRead = { id: string; case_type: "onboarding" | "exit"; person_name: string; event_date: string; department: string | null; context: string | null; responsible_hr_id: string | null; revision: number; invitations: Invitation[] };
export type CollectionState = { survey_id: string; collection_kind: "common" | "personal"; response_count: number; invitations: Invitation[] };
export type NamedResponse = { id: string; survey_id: string; survey_title: string; case_id: string; person_name: string; submitted_at: string; language: "ru" | "kk"; questions: Question[]; answers: Record<string, string | number | string[]> };

export type Auth = { user: { id: string; email: string; is_admin: boolean }; csrf_token: string; demo_mode?: boolean };

export type ActionItem = { id: string; description: string; owner: string | null; due_date: string | null; completed: boolean };
export type ActionPlan = { items: ActionItem[]; revision: number; updated_at: string | null };
export type DemoComment = { response_id: string; question_id: string; text: string; language: string; category: string | null };
export type SurveyReport = {
  survey_id: string;
  title: string;
  total_responses: number;
  status: "empty" | "insufficient_data" | "ready";
  minimum_group_size: number;
  demo_mode: boolean;
  questions: { question: Question; valid_count: number; missing_count: number; invalid_count: number; status: "empty" | "insufficient_data" | "ready"; mean: number | null; distribution: { value: number; count: number; percent: number }[] | null }[];
  comments: DemoComment[];
  themes: { category: string; comment_count: number }[];
  actions: ActionPlan;
};

export class ApiError extends Error {
  status: number;
  issues?: { loc: (string | number)[]; msg: string; type: string }[];

  constructor(status: number, message: string, issues?: ApiError["issues"]) {
    super(message);
    this.status = status;
    this.issues = issues;
  }
}

export async function request<T>(path: string, options: { method?: string; body?: unknown; csrf?: string; anonymous?: boolean; signal?: AbortSignal } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.csrf) headers["X-CSRF-Token"] = options.csrf;
  const response = await fetch(`/api${path}`, {
    method: options.method ?? "GET",
    credentials: options.anonymous ? "omit" : "include",
    headers,
    signal: options.signal,
    ...(options.body !== undefined ? { body: JSON.stringify(options.body) } : {}),
  });
  if (options.signal?.aborted) throw new DOMException("Request aborted", "AbortError");
  if (!response.ok) {
    if (response.status === 401 && !options.anonymous && !path.startsWith("/auth/")) window.dispatchEvent(new Event("hr:session-expired"));
    let detail = "";
    let issues: ApiError["issues"];
    try {
      const data: unknown = await response.json();
      if (typeof data === "object" && data !== null && "detail" in data && typeof data.detail === "string") detail = data.detail;
      if (typeof data === "object" && data !== null && "detail" in data && Array.isArray(data.detail)) issues = data.detail;
    } catch {
      // Some errors do not have a JSON body.
    }
    throw new ApiError(response.status, detail || `Ошибка сервера (${response.status})`, issues);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : "Не удалось связаться с сервером. Проверьте соединение и попробуйте снова.";
}
