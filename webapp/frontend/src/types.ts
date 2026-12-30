export type NavPage =
  | "pipeline"
  | "review"
  | "logs"
  | "rep-analysis"
  | "executive"
  | "activity"
  | "settings";

export interface AuthUser {
  email: string;
  name: string;
  role: "admin" | "user" | string;
}

export interface UserActivitySummary {
  email: string;
  name: string;
  role: string;
  pipelines_run: number;
  last_run_at?: string | null;
}

export interface UserActivityDaily {
  date: string;
  total_runs: number;
  by_user: Record<string, number>;
}

export interface UserActivityRun {
  user_email: string;
  user_name: string;
  pipeline_id: string;
  course_name?: string | null;
  sales_rep_name?: string | null;
  customer_name?: string | null;
  domain?: string | null;
  status?: string | null;
  created_at?: string | null;
}

export interface SalesRep {
  name: string;
  rep_id: string;
}

export interface CatalogCourse {
  id: string;
  batches: Record<string, string>;
}

export interface CatalogInstitute {
  id: string;
  courses: Record<string, CatalogCourse>;
}

export type CourseCatalog = Record<string, CatalogInstitute>;

export interface SheetRecordingItem {
  file_id: string;
  url: string;
  index: number;
  total: number;
}

export interface SheetEntry {
  row_number: number;
  year: number;
  date: string;
  timestamp: string | null;
  time_str: string;
  customer_name: string;
  sales_rep_name: string;
  program_name: string;
  recordings: SheetRecordingItem[];
}

export interface SheetResponse {
  source: string;
  source_label: string;
  warnings: string[];
  entries: SheetEntry[];
}

export interface PipelineJobSummary {
  id: string;
  status: string;
  current_step: string;
  error?: string | null;
  call_id?: string | null;
  sales_rep_name?: string | null;
  rep_id?: string | null;
  customer_name?: string | null;
  course_name?: string | null;
  domain?: string | null;
  total_score?: number | null;
  provisional_score?: number | null;
  projected_score?: number | null;
  grade?: string | null;
  highest_severity?: string | null;
  review_status: string;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  call_date?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  html_ready?: boolean;
  finalization_source?: string;
}

export interface QAFindingItem {
  id: string;
  check_id: string;
  category: string;
  ai_severity: string;
  final_severity: string;
  confidence: string;
  concerns: string[];
  transcript_quote?: string | null;
  timestamp?: string | null;
  timestamp_seconds?: number | null;
  ai_reasons?: string | null;
  official_ground_truth?: string | null;
  status: string;
  is_audit: boolean;
}

export interface AuditFindingItem {
  id: string;
  pipeline_id: string;
  check_id: string;
  category: string;
  status: string;
  final_severity: string;
  confidence: string;
  transcript_quote?: string | null;
  timestamp?: string | null;
  created_at?: string | null;
}

export interface ReviewQueueResponse {
  pending: PipelineJobSummary[];
  finalized: PipelineJobSummary[];
  audit: AuditFindingItem[];
}

export interface ReviewFindingsResponse {
  job: PipelineJobSummary;
  is_provisional: boolean;
  pending_count: number;
  has_audio: boolean;
  findings: QAFindingItem[];
}

export interface TranscriptsResponse {
  cleaned_vtt: string | null;
  cleaned_name: string;
  initial_stt: string | null;
  initial_name: string;
  has_audio: boolean;
}

export interface ReportLogRow {
  id: string;
  pipeline_id?: string | null;
  call_id?: string | null;
  sales_rep_name?: string | null;
  rep_id?: string | null;
  customer_name?: string | null;
  course_name?: string | null;
  course_institute?: string | null;
  domain?: string | null;
  total_score?: number | null;
  grade?: string | null;
  highest_severity?: string | null;
  incident_count?: number | null;
  call_duration?: string | null;
  review_status: string;
  reviewed_by?: string | null;
  html_filename?: string | null;
  cleaned_vtt_filename?: string | null;
  initial_stt_filename?: string | null;
  audio_filename?: string | null;
  audio_mime_type?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  has_html: boolean;
  has_cleaned_vtt: boolean;
  has_initial_stt: boolean;
  has_audio: boolean;
}

export interface RepAnalyticsItem {
  rep_name: string;
  rep_id: string;
  calls: number;
  avg_score: number;
  final_count: number;
  provisional_count: number;
  l3_count: number;
  l2_count: number;
  l1_count: number;
  recent_calls: {
    log_id: string;
    pipeline_id?: string | null;
    course_name?: string | null;
    customer_name?: string | null;
    domain: string;
    total_score?: number | null;
    grade?: string | null;
    highest_severity?: string | null;
    review_status: string;
    created_at?: string | null;
  }[];
}

export interface AnalyticsSummaryResponse {
  kpis: {
    total_calls: number;
    avg_score: number;
    final_count: number;
    provisional_count: number;
    high_sev_count: number;
    l3_count: number;
  };
  reps: RepAnalyticsItem[];
  domains: { domain: string; calls: number; avg_score: number }[];
  trend: { date: string; avg_score: number; calls: number }[];
}
