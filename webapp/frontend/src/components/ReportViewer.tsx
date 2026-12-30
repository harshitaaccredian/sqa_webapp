import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  FileCode2,
  FileText,
  Headphones,
  Loader2,
  Lock,
  ShieldAlert,
} from "lucide-react";
import { api, triggerTextDownload } from "../api/client";
import type {
  QAFindingItem,
  ReviewFindingsResponse,
  TranscriptsResponse,
} from "../types";

interface ReportViewerProps {
  pipelineId: string;
  reviewerId: string;
  onReviewerIdChange: (value: string) => void;
  onBack?: () => void;
  backLabel?: string;
  onReviewStatusChange?: () => void;
}

const CONFIDENCE_CLASSES: Record<string, string> = {
  High: "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-300",
  Medium: "bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300",
  Low: "bg-red-100 text-red-800 dark:bg-red-500/20 dark:text-red-300",
};

const SEV_CLASSES: Record<string, string> = {
  L3: "bg-red-100 text-red-800 dark:bg-red-500/20 dark:text-red-300",
  L2: "bg-orange-100 text-orange-800 dark:bg-orange-500/20 dark:text-orange-300",
  L1: "bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300",
};

function FindingReviewCard({
  finding,
  pipelineId,
  hasAudio,
  reviewerId,
  isSelfReview,
  onSaved,
}: {
  finding: QAFindingItem;
  pipelineId: string;
  hasAudio: boolean;
  reviewerId: string;
  isSelfReview: boolean;
  onSaved: () => void;
}) {
  const [expanded, setExpanded] = useState(true);
  const [action, setAction] = useState<"confirm" | "change" | "dismiss">("confirm");
  const [newSev, setNewSev] = useState<string>(finding.ai_severity || "L2");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const seekStart =
    finding.timestamp_seconds != null ? Math.max(0, finding.timestamp_seconds - 15) : null;
  const seekEnd =
    finding.timestamp_seconds != null ? finding.timestamp_seconds + 15 : null;

  const handlePlayWindow = () => {
    const el = audioRef.current;
    if (!el || seekStart === null) return;
    el.currentTime = seekStart;
    el.play().catch(() => {});
  };

  const handleTimeUpdate = () => {
    const el = audioRef.current;
    if (!el || seekEnd === null) return;
    if (el.currentTime > seekEnd) {
      el.pause();
    }
  };

  const handleSave = async () => {
    setError(null);
    if (!reviewerId.trim()) {
      setError("Please enter your Auditor Name / ID above before saving.");
      return;
    }
    if (action !== "confirm" && !reason.trim()) {
      setError("Please provide an Override / Dismissal Reason.");
      return;
    }
    setSaving(true);
    try {
      await api.submitReview(pipelineId, {
        reviewer_id: reviewerId.trim(),
        reviews: [
          {
            finding_id: finding.id,
            action,
            new_severity: action === "change" ? newSev : finding.ai_severity,
            override_reason: reason.trim() || "Confirmed by auditor",
          },
        ],
      });
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save review.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#101622]">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-3 bg-slate-50 px-4 py-3 text-left transition-colors hover:bg-slate-100 dark:bg-slate-900/60 dark:hover:bg-slate-800/60"
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-display text-sm font-semibold text-slate-900 dark:text-white">
            {finding.category} — {finding.check_id}
          </span>
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-bold ${
              SEV_CLASSES[finding.ai_severity] || "bg-slate-100 text-slate-700"
            }`}
          >
            {finding.ai_severity}
          </span>
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
              CONFIDENCE_CLASSES[finding.confidence] || "bg-slate-100 text-slate-700"
            }`}
          >
            {finding.confidence} confidence
          </span>
          {finding.timestamp && (
            <span className="rounded bg-blue-50 px-2 py-0.5 font-mono text-xs text-blue-700 dark:bg-blue-500/15 dark:text-blue-300">
              {finding.timestamp}
            </span>
          )}
        </div>
        {expanded ? (
          <ChevronUp className="h-4 w-4 shrink-0 text-slate-500" />
        ) : (
          <ChevronDown className="h-4 w-4 shrink-0 text-slate-500" />
        )}
      </button>

      {expanded && (
        <div className="space-y-4 p-4">
          {finding.concerns && finding.concerns.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 dark:border-amber-900/60 dark:bg-amber-950/30">
              <div className="mb-1 text-xs font-semibold text-amber-900 dark:text-amber-300">
                Verification Concerns Identified
              </div>
              <ul className="list-disc space-y-0.5 pl-4 text-xs text-amber-800 dark:text-amber-200/90">
                {finding.concerns.map((c, idx) => (
                  <li key={idx}>{c}</li>
                ))}
              </ul>
            </div>
          )}

          {finding.transcript_quote && (
            <blockquote className="rounded-r-lg border-l-4 border-blue-500 bg-blue-50/60 px-3.5 py-2.5 text-sm italic text-slate-700 dark:bg-blue-500/10 dark:text-slate-200">
              <span className="mr-1.5 not-italic font-semibold text-blue-700 dark:text-blue-400">
                Rep verbatim:
              </span>
              "{finding.transcript_quote}"
            </blockquote>
          )}

          {hasAudio && (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900/40">
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                  <Headphones className="h-3.5 w-3.5 text-blue-600 dark:text-blue-400" />
                  {seekStart !== null
                    ? `Listen to flagged segment (${finding.timestamp} ±15s)`
                    : "Listen to call recording"}
                </div>
                {seekStart !== null && (
                  <button
                    type="button"
                    onClick={handlePlayWindow}
                    className="rounded-md bg-blue-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-blue-700"
                  >
                    Jump to Segment
                  </button>
                )}
              </div>
              <audio
                ref={audioRef}
                controls
                preload="metadata"
                onTimeUpdate={handleTimeUpdate}
                src={api.getAudioUrl(pipelineId)}
                className="h-9 w-full"
              />
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
              <div className="mb-1 text-xs font-semibold text-slate-500 dark:text-slate-400">
                Violation Grounds
              </div>
              <p className="text-xs leading-relaxed text-slate-700 dark:text-slate-300">
                {finding.ai_reasons || "Not provided"}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
              <div className="mb-1 text-xs font-semibold text-slate-500 dark:text-slate-400">
                Official Ground Truth
              </div>
              <p className="text-xs leading-relaxed text-slate-700 dark:text-slate-300">
                {finding.official_ground_truth || "Course data / Partner policy"}
              </p>
            </div>
          </div>

          <div className="space-y-3 border-t border-slate-200 pt-3 dark:border-slate-800">
            <div className="flex flex-wrap gap-2">
              {[
                { id: "confirm", label: `Confirm (Keep ${finding.ai_severity})` },
                { id: "change", label: "Change Severity" },
                { id: "dismiss", label: "Dismiss (False Positive)" },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setAction(opt.id as "confirm" | "change" | "dismiss")}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                    action === opt.id
                      ? "border-blue-600 bg-blue-600 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            {action === "change" && (
              <div className="max-w-[200px]">
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  New Severity
                </label>
                <select
                  value={newSev}
                  onChange={(e) => setNewSev(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                >
                  <option value="L1">L1</option>
                  <option value="L2">L2</option>
                  <option value="L3">L3</option>
                </select>
              </div>
            )}

            <div>
              <input
                type="text"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder={
                  action === "confirm"
                    ? "Optional note (defaults to 'Confirmed by auditor')…"
                    : "Mandatory override / dismissal reason…"
                }
                className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              />
            </div>

            {error && (
              <div className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700 dark:bg-red-950/40 dark:text-red-300">
                {error}
              </div>
            )}

            <button
              type="button"
              onClick={handleSave}
              disabled={saving || !reviewerId.trim() || isSelfReview}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              Save Finding Review
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export const ReportViewer: React.FC<ReportViewerProps> = ({
  pipelineId,
  reviewerId,
  onReviewerIdChange,
  onBack,
  backLabel = "Back",
  onReviewStatusChange,
}) => {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [htmlContent, setHtmlContent] = useState<string>("");
  const [reviewData, setReviewData] = useState<ReviewFindingsResponse | null>(null);
  const [transcripts, setTranscripts] = useState<TranscriptsResponse | null>(null);
  const [showTranscripts, setShowTranscripts] = useState(false);
  const [tsTab, setTsTab] = useState<"cleaned" | "initial">("cleaned");

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [htmlRes, revRes, tsRes] = await Promise.allSettled([
        api.getReportHtml(pipelineId),
        api.getReviewFindings(pipelineId),
        api.getTranscripts(pipelineId),
      ]);

      if (htmlRes.status === "fulfilled") {
        setHtmlContent(htmlRes.value);
      } else {
        setError(htmlRes.reason?.message || "Failed to load HTML report.");
      }

      if (revRes.status === "fulfilled") {
        setReviewData(revRes.value);
      } else {
        setReviewData(null);
      }

      if (tsRes.status === "fulfilled") {
        setTranscripts(tsRes.value);
      } else {
        setTranscripts(null);
      }
    } finally {
      setLoading(false);
    }
  }, [pipelineId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const job = reviewData?.job;
  const isProvisional = Boolean(reviewData?.is_provisional);
  const pendingFindings = (reviewData?.findings || []).filter(
    (f) => f.status === "pending_review" || f.status === "audit_pending"
  );

  const isSelfReview = (() => {
    const rev = reviewerId.trim().toLowerCase();
    if (!rev || !job) return false;
    if (job.rep_id && job.rep_id.trim().toLowerCase() === rev) return true;
    if (job.sales_rep_name && job.sales_rep_name.trim().toLowerCase() === rev) return true;
    return false;
  })();

  const handleFindingSaved = async () => {
    await loadAll();
    onReviewStatusChange?.();
  };

  if (loading) {
    return (
      <div className="flex min-h-[320px] items-center justify-center rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#101622]">
        <div className="flex items-center gap-2.5 text-sm text-slate-600 dark:text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
          Loading QA report and findings…
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Top toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:bg-[#101622] dark:text-slate-200 dark:hover:bg-slate-800"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              {backLabel}
            </button>
          )}
          <div>
            <h2 className="font-display text-lg font-bold text-slate-900 dark:text-white">
              {job?.course_name || "QA Report"}
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              ID: <span className="font-mono">{pipelineId.slice(0, 8)}</span>
              {job?.sales_rep_name ? ` · Rep: ${job.sales_rep_name}` : ""}
              {job?.customer_name ? ` · Customer: ${job.customer_name}` : ""}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {isProvisional ? (
            <button
              type="button"
              disabled
              title="Download is disabled while report is provisional pending human review."
              className="inline-flex cursor-not-allowed items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-100 px-3.5 py-2 text-xs font-semibold text-slate-400 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-500"
            >
              <Lock className="h-3.5 w-3.5" />
              Download HTML (Provisional)
            </button>
          ) : (
            <a
              href={api.getReportDownloadUrl(pipelineId)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700"
            >
              <Download className="h-3.5 w-3.5" />
              Download HTML Report (FINAL)
            </a>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </div>
      )}

      {/* Status banner & HITL section */}
      {reviewData && !isProvisional && pendingFindings.length === 0 && (
        <div className="flex items-center gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/30 dark:text-emerald-300">
          <CheckCircle2 className="h-4.5 w-4.5 shrink-0" />
          <span>
            <strong>Report Status: FINAL</strong> —{" "}
            {job?.reviewed_by
              ? `Reviewed by ${job.reviewed_by}${
                  job.reviewed_at ? ` on ${new Date(job.reviewed_at).toLocaleString()}` : ""
                }`
              : "High-confidence automated findings accepted."}
          </span>
        </div>
      )}

      {reviewData && (isProvisional || pendingFindings.length > 0) && (
        <div className="space-y-4 rounded-2xl border border-amber-200 bg-amber-50/50 p-5 dark:border-amber-900/60 dark:bg-amber-950/20">
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600 dark:text-amber-400" />
            <div>
              <h3 className="font-display text-sm font-bold text-amber-900 dark:text-amber-200">
                PROVISIONAL QA REPORT — Human Verification Required ({pendingFindings.length} pending)
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-amber-800 dark:text-amber-300/90">
                Provisional score excludes penalties for unverified findings. Confirm, change, or dismiss
                each finding below to finalize and recalculate the deterministic score.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-amber-200/80 bg-white p-3.5 dark:border-slate-800 dark:bg-[#101622]">
              <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
                Current Provisional Score
              </div>
              <div className="mt-1 font-display text-2xl font-bold tabular-nums text-slate-900 dark:text-white">
                {job?.provisional_score ?? job?.total_score ?? "—"}
                <span className="text-sm font-medium text-slate-400">/100</span>
              </div>
            </div>
            <div className="rounded-xl border border-amber-200/80 bg-white p-3.5 dark:border-slate-800 dark:bg-[#101622]">
              <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
                Projected Score (if confirmed)
              </div>
              <div className="mt-1 font-display text-2xl font-bold tabular-nums text-blue-600 dark:text-blue-400">
                {job?.projected_score ?? "—"}
                <span className="text-sm font-medium text-slate-400">/100</span>
              </div>
            </div>
            <div className="rounded-xl border border-amber-200/80 bg-white p-3.5 dark:border-slate-800 dark:bg-[#101622]">
              <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
                Highest Severity
              </div>
              <div className="mt-1 font-display text-2xl font-bold text-slate-900 dark:text-white">
                {job?.highest_severity || "L3"}
              </div>
            </div>
          </div>

          {!reviewerId.trim() && (
            <div className="flex flex-col gap-2 rounded-xl border border-blue-200 bg-blue-50 p-3.5 sm:flex-row sm:items-center dark:border-blue-900/60 dark:bg-blue-950/30">
              <span className="text-xs font-semibold text-blue-800 dark:text-blue-300">
                Enter Auditor Name / ID to unlock review actions:
              </span>
              <input
                type="text"
                value={reviewerId}
                onChange={(e) => onReviewerIdChange(e.target.value)}
                placeholder="Your name or email…"
                className="flex-1 rounded-lg border border-blue-200 bg-white px-3 py-1.5 text-xs text-slate-900 focus:border-blue-500 focus:outline-none dark:border-blue-800 dark:bg-slate-900 dark:text-slate-100"
              />
            </div>
          )}

          {isSelfReview && (
            <div className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-semibold text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              Self-approval blocked: You cannot review your own call. Enter an independent auditor name.
            </div>
          )}

          <div className="space-y-3">
            {pendingFindings.map((f) => (
              <FindingReviewCard
                key={f.id}
                finding={f}
                pipelineId={pipelineId}
                hasAudio={Boolean(reviewData.has_audio)}
                reviewerId={reviewerId}
                isSelfReview={isSelfReview}
                onSaved={handleFindingSaved}
              />
            ))}
          </div>
        </div>
      )}

      {/* Embedded QA HTML Report */}
      {htmlContent && (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-[#101622]">
          <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-4 py-2.5 dark:border-slate-800 dark:bg-slate-900/50">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-700 dark:text-slate-200">
              <FileCode2 className="h-4 w-4 text-blue-600 dark:text-blue-400" />
              QA Report Preview
            </div>
            <span className="font-mono text-[11px] text-slate-400">
              {isProvisional ? "PROVISIONAL" : "FINAL"}
            </span>
          </div>
          <iframe
            title={`QA Report ${pipelineId}`}
            srcDoc={htmlContent}
            className="h-[780px] w-full border-0 bg-white"
            sandbox="allow-scripts allow-same-origin allow-popups"
          />
        </div>
      )}

      {/* Transcripts Download & Inspection Panel */}
      <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-[#101622]">
        <button
          type="button"
          onClick={() => setShowTranscripts((v) => !v)}
          className="flex w-full items-center justify-between px-5 py-3.5 text-left transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/40"
        >
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
            <FileText className="h-4 w-4 text-blue-600 dark:text-blue-400" />
            Call Transcripts (Cleaned VTT & Initial STT Files)
          </div>
          {showTranscripts ? (
            <ChevronUp className="h-4 w-4 text-slate-500" />
          ) : (
            <ChevronDown className="h-4 w-4 text-slate-500" />
          )}
        </button>

        {showTranscripts && (
          <div className="space-y-4 border-t border-slate-200 p-5 dark:border-slate-800">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-xl border border-slate-200 p-3 dark:border-slate-800">
                <div className="min-w-0 pr-2">
                  <div className="text-xs font-semibold text-slate-900 dark:text-white">
                    Cleaned VTT File
                  </div>
                  <div className="truncate font-mono text-[11px] text-slate-500">
                    {transcripts?.cleaned_name || "Not available"}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={!transcripts?.cleaned_vtt}
                  onClick={() =>
                    transcripts?.cleaned_vtt &&
                    triggerTextDownload(
                      transcripts.cleaned_vtt,
                      transcripts.cleaned_name,
                      "text/vtt"
                    )
                  }
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Download className="h-3.5 w-3.5" />
                  Download
                </button>
              </div>

              <div className="flex items-center justify-between rounded-xl border border-slate-200 p-3 dark:border-slate-800">
                <div className="min-w-0 pr-2">
                  <div className="text-xs font-semibold text-slate-900 dark:text-white">
                    Initial STT File
                  </div>
                  <div className="truncate font-mono text-[11px] text-slate-500">
                    {transcripts?.initial_name || "Not available"}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={!transcripts?.initial_stt}
                  onClick={() =>
                    transcripts?.initial_stt &&
                    triggerTextDownload(
                      transcripts.initial_stt,
                      transcripts.initial_name,
                      transcripts.initial_name.endsWith(".vtt") ? "text/vtt" : "text/plain"
                    )
                  }
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Download className="h-3.5 w-3.5" />
                  Download
                </button>
              </div>
            </div>

            {(transcripts?.cleaned_vtt || transcripts?.initial_stt) && (
              <div>
                <div className="mb-2 flex gap-2 border-b border-slate-200 pb-2 dark:border-slate-800">
                  <button
                    type="button"
                    onClick={() => setTsTab("cleaned")}
                    className={`rounded-md px-3 py-1 text-xs font-semibold transition-colors ${
                      tsTab === "cleaned"
                        ? "bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-400"
                        : "text-slate-500 hover:text-slate-800 dark:text-slate-400"
                    }`}
                  >
                    Cleaned VTT Preview
                  </button>
                  <button
                    type="button"
                    onClick={() => setTsTab("initial")}
                    className={`rounded-md px-3 py-1 text-xs font-semibold transition-colors ${
                      tsTab === "initial"
                        ? "bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-400"
                        : "text-slate-500 hover:text-slate-800 dark:text-slate-400"
                    }`}
                  >
                    Initial STT Preview
                  </button>
                </div>
                <pre className="max-h-96 overflow-auto rounded-xl border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-relaxed text-slate-800 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200">
                  {tsTab === "cleaned"
                    ? transcripts?.cleaned_vtt || "Cleaned VTT preview not available."
                    : transcripts?.initial_stt || "Initial STT preview not available."}
                </pre>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
