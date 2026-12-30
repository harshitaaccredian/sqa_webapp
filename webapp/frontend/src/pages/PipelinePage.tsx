import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  FileAudio,
  FileSpreadsheet,
  Loader2,
  Play,
  RefreshCw,
  Square,
  Upload,
} from "lucide-react";
import { api } from "../api/client";
import type { CourseCatalog, SalesRep, SheetEntry, SheetRecordingItem } from "../types";
import { ReportViewer } from "../components/ReportViewer";
import { RepCombobox } from "../components/RepCombobox";

interface PipelinePageProps {
  isAdmin?: boolean;
  reviewerId: string;
  onReviewerIdChange: (value: string) => void;
  activePipelineId: string | null;
  onActivePipelineIdChange: (id: string | null) => void;
  completedPipelineId: string | null;
  onCompletedPipelineIdChange: (id: string | null) => void;
  onJobCompleted?: () => void;
}

const PIPELINE_STEPS = [
  { key: "STT_SUBMITTED", label: "Speech-to-Text" },
  { key: "CLEANING", label: "Transcript Cleanup" },
  { key: "ANALYZING", label: "AI QA Analysis" },
  { key: "REPORT_GEN", label: "Report Generation" },
  { key: "DONE", label: "Complete" },
];

export const PipelinePage: React.FC<PipelinePageProps> = ({
  isAdmin = false,
  reviewerId,
  onReviewerIdChange,
  activePipelineId,
  onActivePipelineIdChange,
  completedPipelineId,
  onCompletedPipelineIdChange,
  onJobCompleted,
}) => {
  // Reference data
  const [domains, setDomains] = useState<string[]>([]);
  const [salesReps, setSalesReps] = useState<SalesRep[]>([]);
  const [catalog, setCatalog] = useState<CourseCatalog>({});
  const [catalogLoading, setCatalogLoading] = useState(true);

  // Recording mode
  const [recordingMode, setRecordingMode] = useState<"upload" | "sheet">("upload");
  const [recordingFile, setRecordingFile] = useState<File | null>(null);
  const [isDraggingRecording, setIsDraggingRecording] = useState(false);

  // Sheet mode
  const [sheetWarnings, setSheetWarnings] = useState<string[]>([]);
  const [sheetEntries, setSheetEntries] = useState<SheetEntry[]>([]);
  const [sheetLoading, setSheetLoading] = useState(false);
  const [sheetError, setSheetError] = useState<string | null>(null);
  const [selectedYear, setSelectedYear] = useState<number | "">("");
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [selectedSheetOptionId, setSelectedSheetOptionId] = useState<string>("");

  // Course mode
  const [courseMode, setCourseMode] = useState<"catalog" | "csv">("catalog");
  const [selectedInst, setSelectedInst] = useState("");
  const [selectedCourse, setSelectedCourse] = useState("");
  const [selectedBatchNum, setSelectedBatchNum] = useState("");
  const [courseFile, setCourseFile] = useState<File | null>(null);
  const [isDraggingCourse, setIsDraggingCourse] = useState(false);

  const RECORDING_EXTS = [
    ".mp3", ".mp4", ".m4a", ".flac", ".wav", ".ogg",
    ".srt", ".vtt", ".json", ".txt", ".opus", ".webm",
  ];

  const handleRecordingDrop = (e: React.DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDraggingRecording(false);
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    const ext = file.name.includes(".") ? "." + file.name.split(".").pop()!.toLowerCase() : "";
    if (!RECORDING_EXTS.includes(ext)) {
      setFormError(`Unsupported file type "${ext || file.name}". Allowed: ${RECORDING_EXTS.join(", ")}`);
      return;
    }
    setFormError(null);
    setRecordingFile(file);
  };

  const handleCourseDrop = (e: React.DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDraggingCourse(false);
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setFormError(`Unsupported file type for course data. Please drop a .csv file.`);
      return;
    }
    setFormError(null);
    setCourseFile(file);
  };

  // Metadata fields
  const [domain, setDomain] = useState("");
  const [customerName, setCustomerName] = useState("");
  const [salesRepName, setSalesRepName] = useState("");
  const [repId, setRepId] = useState("");
  const [callId, setCallId] = useState("");

  // Execution / polling state
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [currentStep, setCurrentStep] = useState<string>("PENDING");
  const [jobError, setJobError] = useState<string | null>(null);

  // Load config & catalog once
  useEffect(() => {
    api.getDomains().then((r) => setDomains(r.domains)).catch(() => {});
    api.getSalesReps().then((r) => setSalesReps(r.reps)).catch(() => {});
    setCatalogLoading(true);
    api
      .getCatalog()
      .then((r) => setCatalog(r.catalog || {}))
      .catch(() => setCatalog({}))
      .finally(() => setCatalogLoading(false));
  }, []);

  const loadSheet = useCallback(async () => {
    setSheetLoading(true);
    setSheetError(null);
    try {
      const res = await api.getSheetRecordings();
      setSheetEntries(res.entries || []);
      setSheetWarnings(res.warnings || []);
      const years = Array.from(new Set((res.entries || []).map((e) => e.year))).sort((a, b) => b - a);
      if (years.length > 0) {
        setSelectedYear(years[0]);
        const dates = Array.from(
          new Set((res.entries || []).filter((e) => e.year === years[0]).map((e) => e.date))
        ).sort((a, b) => b.localeCompare(a));
        if (dates.length > 0) setSelectedDate(dates[0]);
      }
    } catch (err) {
      setSheetError(err instanceof Error ? err.message : "Failed to load recordings.");
      setSheetEntries([]);
    } finally {
      setSheetLoading(false);
    }
  }, []);

  useEffect(() => {
    if (recordingMode === "sheet" && sheetEntries.length === 0 && !sheetLoading && !sheetError) {
      loadSheet();
    }
  }, [recordingMode, sheetEntries.length, sheetLoading, sheetError, loadSheet]);

  // Derived sheet dropdown options
  const availableYears = useMemo(
    () => Array.from(new Set(sheetEntries.map((e) => e.year))).sort((a, b) => b - a),
    [sheetEntries]
  );

  const datesInYear = useMemo(
    () =>
      selectedYear === ""
        ? []
        : Array.from(
            new Set(sheetEntries.filter((e) => e.year === selectedYear).map((e) => e.date))
          ).sort((a, b) => b.localeCompare(a)),
    [sheetEntries, selectedYear]
  );

  const dayRecordingOptions = useMemo(() => {
    const out: {
      id: string;
      label: string;
      entry: SheetEntry;
      recording: SheetRecordingItem;
    }[] = [];
    for (const e of sheetEntries) {
      if (e.year === selectedYear && e.date === selectedDate) {
        for (const rec of e.recordings) {
          const tag = rec.total > 1 ? `Rec ${rec.index}/${rec.total}` : "Rec";
          out.push({
            id: `row${e.row_number}_${rec.file_id}`,
            label: `${e.time_str} · ${e.customer_name || "Customer"} · ${e.sales_rep_name || "Rep"} [${tag}]`,
            entry: e,
            recording: rec,
          });
        }
      }
    }
    return out;
  }, [sheetEntries, selectedYear, selectedDate]);

  const selectedSheetOption = useMemo(
    () => dayRecordingOptions.find((o) => o.id === selectedSheetOptionId) || null,
    [dayRecordingOptions, selectedSheetOptionId]
  );

  // Auto-fill when a sheet recording is chosen
  const handleSelectSheetOption = (optId: string) => {
    setSelectedSheetOptionId(optId);
    const opt = dayRecordingOptions.find((o) => o.id === optId);
    if (!opt) return;
    setCustomerName(opt.entry.customer_name || "");
    const rawRep = (opt.entry.sales_rep_name || "").trim();
    if (rawRep) {
      const match = salesReps.find((r) => r.name.toLowerCase() === rawRep.toLowerCase());
      if (match) {
        setSalesRepName(match.name);
        setRepId(match.rep_id);
      } else {
        setSalesRepName(rawRep);
        setRepId("");
      }
    }
  };

  // Rep dropdown handler
  const dynamicRepOptions = useMemo(() => {
    const names = salesReps.map((r) => r.name);
    if (salesRepName && !names.some((n) => n.toLowerCase() === salesRepName.toLowerCase())) {
      names.push(salesRepName);
      names.sort((a, b) => a.localeCompare(b));
    }
    return names;
  }, [salesReps, salesRepName]);

  const handleRepChange = (value: string) => {
    setSalesRepName(value);
    const match = salesReps.find((r) => r.name === value);
    setRepId(match ? match.rep_id : "");
  };

  // Derived catalog cascading options
  const institutesList = useMemo(() => Object.keys(catalog).sort(), [catalog]);
  const coursesList = useMemo(
    () => (selectedInst && catalog[selectedInst] ? Object.keys(catalog[selectedInst].courses).sort() : []),
    [catalog, selectedInst]
  );
  const batchesList = useMemo(() => {
    if (!selectedInst || !selectedCourse) return [];
    const map = catalog[selectedInst]?.courses?.[selectedCourse]?.batches || {};
    return Object.keys(map).sort((a, b) => {
      const na = Number(a);
      const nb = Number(b);
      if (!Number.isNaN(na) && !Number.isNaN(nb)) return na - nb;
      return a.localeCompare(b);
    });
  }, [catalog, selectedInst, selectedCourse]);

  const selectedBatchId =
    selectedInst && selectedCourse && selectedBatchNum
      ? catalog[selectedInst]?.courses?.[selectedCourse]?.batches?.[selectedBatchNum] || ""
      : "";

  // Non-blocking status polling
  useEffect(() => {
    if (!activePipelineId) return;
    let cancelled = false;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const job = await api.getPipelineJob(activePipelineId);
        if (cancelled) return;
        setCurrentStep(job.current_step || job.status || "PROCESSING");
        if (job.status === "DONE" || job.html_ready) {
          onActivePipelineIdChange(null);
          onCompletedPipelineIdChange(activePipelineId);
          onJobCompleted?.();
          return;
        }
        if (job.status === "FAILED") {
          setJobError(job.error || "Pipeline failed.");
          onActivePipelineIdChange(null);
          return;
        }
      } catch {
        // Keep polling on transient error
      }
      timer = window.setTimeout(poll, 3000);
    };

    poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [activePipelineId, onActivePipelineIdChange, onCompletedPipelineIdChange, onJobCompleted]);

  const handleRunPipeline = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setJobError(null);

    if (recordingMode === "upload" && !recordingFile) {
      setFormError("Please upload a Recording or Transcript to proceed.");
      return;
    }
    if (recordingMode === "sheet" && !selectedSheetOption) {
      setFormError("Please select a recording from the Punch-In Sheet to proceed.");
      return;
    }
    if (courseMode === "catalog" && !selectedBatchId) {
      setFormError("Please select an Institution, Course, and Batch Number.");
      return;
    }
    if (courseMode === "csv" && !courseFile) {
      setFormError("Please upload Course Data (CSV) to proceed.");
      return;
    }
    if (!domain) {
      setFormError("Please select a Domain before running the pipeline.");
      return;
    }
    if (!customerName.trim()) {
      setFormError("Please enter the Customer Name before running the pipeline.");
      return;
    }
    if (!salesRepName.trim()) {
      setFormError("Please select a Sales Rep Name before running the pipeline.");
      return;
    }
    if (!repId.trim()) {
      setFormError("Please enter the Rep ID before running the pipeline.");
      return;
    }

    const fd = new FormData();
    fd.append("recording_input_mode", recordingMode);
    fd.append("course_input_mode", courseMode);
    fd.append("domain", domain);
    if (customerName) fd.append("customer_name", customerName);
    if (salesRepName) fd.append("sales_rep_name", salesRepName);
    if (repId) fd.append("rep_id", repId);
    if (callId) fd.append("call_id", callId);

    if (courseMode === "catalog") {
      fd.append("batch_id", selectedBatchId);
    } else if (courseFile) {
      fd.append("course_file", courseFile);
    }

    if (recordingMode === "upload" && recordingFile) {
      fd.append("recording_file", recordingFile);
    } else if (selectedSheetOption) {
      fd.append("sheet_recording_url", selectedSheetOption.recording.url);
      fd.append("sheet_customer_name", selectedSheetOption.entry.customer_name || "");
      fd.append("sheet_sales_rep_name", selectedSheetOption.entry.sales_rep_name || "");
      fd.append("sheet_date", selectedSheetOption.entry.date || "");
      if (selectedSheetOption.entry.timestamp) {
        fd.append("sheet_timestamp", selectedSheetOption.entry.timestamp);
      }
    }

    setSubmitting(true);
    try {
      const res = await api.runPipeline(fd);
      onCompletedPipelineIdChange(null);
      setCurrentStep(res.current_step || res.status || "PENDING");
      onActivePipelineIdChange(res.pipeline_id);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to start pipeline.");
    } finally {
      setSubmitting(false);
    }
  };

  // If a report is ready to view, render ReportViewer cleanly
  if (completedPipelineId) {
    return (
      <ReportViewer
        pipelineId={completedPipelineId}
        reviewerId={reviewerId}
        onReviewerIdChange={onReviewerIdChange}
        onBack={() => onCompletedPipelineIdChange(null)}
        backLabel="New Pipeline Run"
        onReviewStatusChange={onJobCompleted}
      />
    );
  }

  const activeStepIdx = PIPELINE_STEPS.findIndex((s) =>
    currentStep.toUpperCase().includes(s.key.replace("_SUBMITTED", ""))
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Sales Call Quality Assurance
        </h1>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          Upload a call recording or pick one from the Punch-In Sheet, pair it with course data, and run the automated QA pipeline.
        </p>
      </div>

      {/* Live Processing Card */}
      {activePipelineId && (
        <div className="rounded-2xl border border-blue-200 bg-blue-50/70 p-6 dark:border-blue-900/60 dark:bg-blue-950/30">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <Loader2 className="h-5 w-5 animate-spin text-blue-600 dark:text-blue-400" />
              <div>
                <h3 className="font-display text-base font-bold text-blue-900 dark:text-blue-200">
                  Pipeline Processing
                </h3>
                <p className="text-xs text-blue-700 dark:text-blue-300">
                  Job ID: <span className="font-mono">{activePipelineId}</span> · Current Step:{" "}
                  <span className="font-mono font-semibold">{currentStep}</span>
                </p>
              </div>
            </div>
            {isAdmin && (
              <button
                type="button"
                onClick={async () => {
                  if (!activePipelineId) return;
                  if (!window.confirm("Stop this running pipeline?")) return;
                  try {
                    await api.stopPipelineJob(activePipelineId);
                    onActivePipelineIdChange(null);
                    setJobError("Pipeline stopped by administrator.");
                  } catch (err) {
                    setJobError(err instanceof Error ? err.message : "Failed to stop pipeline.");
                  }
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50 dark:border-red-900/60 dark:bg-slate-900 dark:text-red-400"
              >
                <Square className="h-3.5 w-3.5 fill-current" />
                Stop Pipeline
              </button>
            )}
          </div>

          <div className="mt-5 grid grid-cols-2 gap-2 sm:grid-cols-5">
            {PIPELINE_STEPS.map((step, i) => {
              const isDone = activeStepIdx > i;
              const isCurrent = activeStepIdx === i || (activeStepIdx === -1 && i === 0);
              return (
                <div
                  key={step.key}
                  className={`rounded-lg border px-3 py-2 text-xs font-semibold ${
                    isDone
                      ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300"
                      : isCurrent
                      ? "border-blue-300 bg-white text-blue-700 shadow-sm dark:border-blue-700 dark:bg-slate-900 dark:text-blue-300"
                      : "border-slate-200/70 bg-white/60 text-slate-400 dark:border-slate-800 dark:bg-slate-900/40 dark:text-slate-500"
                  }`}
                >
                  <div className="flex items-center gap-1.5">
                    {isDone && <CheckCircle2 className="h-3.5 w-3.5" />}
                    <span>{step.label}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {jobError && (
        <div className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>Pipeline failed: {jobError}</span>
        </div>
      )}

      <form onSubmit={handleRunPipeline} className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left column: Recording & Course */}
        <div className="space-y-6 lg:col-span-7">
          {/* Recording / Transcript Card */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <FileAudio className="h-4.5 w-4.5 text-blue-600 dark:text-blue-400" />
                <h2 className="font-display text-base font-bold text-slate-900 dark:text-white">
                  Recording / Transcript
                </h2>
              </div>
              <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 dark:border-slate-700 dark:bg-slate-900">
                <button
                  type="button"
                  onClick={() => setRecordingMode("upload")}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                    recordingMode === "upload"
                      ? "bg-blue-600 text-white shadow-sm"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400"
                  }`}
                >
                  Upload File
                </button>
                <button
                  type="button"
                  onClick={() => setRecordingMode("sheet")}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                    recordingMode === "sheet"
                      ? "bg-blue-600 text-white shadow-sm"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400"
                  }`}
                >
                  Pick from Sheet
                </button>
              </div>
            </div>

            {recordingMode === "upload" ? (
              <label
                onDragEnter={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setIsDraggingRecording(true);
                }}
                onDragOver={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setIsDraggingRecording(true);
                }}
                onDragLeave={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setIsDraggingRecording(false);
                }}
                onDrop={handleRecordingDrop}
                className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
                  isDraggingRecording
                    ? "border-blue-500 bg-blue-50 dark:border-blue-400 dark:bg-blue-500/15"
                    : "border-slate-200 bg-slate-50/70 hover:border-blue-400 hover:bg-blue-50/40 dark:border-slate-700 dark:bg-slate-900/40 dark:hover:border-blue-500"
                }`}
              >
                <Upload className="mb-2.5 h-7 w-7 text-blue-600 dark:text-blue-400" />
                <span className="text-sm font-semibold text-slate-800 dark:text-slate-200">
                  {recordingFile
                    ? recordingFile.name
                    : isDraggingRecording
                    ? "Drop your recording or transcript here"
                    : "Drag & drop or click to choose audio / transcript file"}
                </span>
                <span className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  MP3, MP4, M4A, WAV, FLAC, OGG, OPUS, WEBM, SRT, VTT, JSON, TXT
                </span>
                <input
                  type="file"
                  className="hidden"
                  accept=".mp3,.mp4,.m4a,.flac,.wav,.ogg,.srt,.vtt,.json,.txt,.opus,.webm"
                  onChange={(e) => {
                    setFormError(null);
                    setRecordingFile(e.target.files?.[0] || null);
                  }}
                />
              </label>
            ) : (
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-slate-500 dark:text-slate-400">
                    {sheetLoading
                      ? "Loading recordings…"
                      : `${sheetEntries.length} recording${sheetEntries.length === 1 ? "" : "s"} available`}
                  </span>
                  <button
                    type="button"
                    onClick={() => loadSheet()}
                    disabled={sheetLoading}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${sheetLoading ? "animate-spin" : ""}`} />
                    Refresh
                  </button>
                </div>

                {sheetWarnings.map((w, idx) => (
                  <p key={idx} className="text-xs text-amber-600 dark:text-amber-400">
                    {w}
                  </p>
                ))}

                {sheetError && (
                  <div className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700 dark:bg-red-950/40 dark:text-red-300">
                    {sheetError}
                  </div>
                )}

                {sheetEntries.length > 0 && (
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                        Year
                      </label>
                      <select
                        value={selectedYear}
                        onChange={(e) => {
                          const yr = Number(e.target.value);
                          setSelectedYear(yr);
                          const dates = Array.from(
                            new Set(sheetEntries.filter((x) => x.year === yr).map((x) => x.date))
                          ).sort((a, b) => b.localeCompare(a));
                          setSelectedDate(dates[0] || "");
                          setSelectedSheetOptionId("");
                        }}
                        className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                      >
                        {availableYears.map((y) => (
                          <option key={y} value={y}>
                            {y}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                        Date
                      </label>
                      <input
                        type="date"
                        value={selectedDate}
                        min={selectedYear ? `${selectedYear}-01-01` : undefined}
                        max={selectedYear ? `${selectedYear}-12-31` : undefined}
                        onChange={(e) => {
                          setSelectedDate(e.target.value);
                          setSelectedSheetOptionId("");
                        }}
                        className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                      />
                    </div>

                    {selectedDate && dayRecordingOptions.length === 0 && (
                      <div className="rounded-lg border border-blue-100 bg-blue-50/70 px-3 py-2 text-xs text-blue-800 sm:col-span-2 dark:border-blue-900/50 dark:bg-blue-950/30 dark:text-blue-300">
                        <span>No recordings found on {selectedDate}. Recent dates: </span>
                        <span className="mt-1 inline-flex flex-wrap gap-1.5">
                          {datesInYear.slice(0, 5).map((d) => (
                            <button
                              key={d}
                              type="button"
                              onClick={() => {
                                setSelectedDate(d);
                                setSelectedSheetOptionId("");
                              }}
                              className="rounded border border-blue-200 bg-white px-1.5 py-0.5 font-mono text-[11px] font-medium text-blue-700 hover:bg-blue-100 dark:border-blue-800 dark:bg-slate-900 dark:text-blue-300"
                            >
                              {d}
                            </button>
                          ))}
                        </span>
                      </div>
                    )}

                    <div className="sm:col-span-2">
                      <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                        Available Recordings ({dayRecordingOptions.length})
                      </label>
                      <select
                        value={selectedSheetOptionId}
                        onChange={(e) => handleSelectSheetOption(e.target.value)}
                        className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                      >
                        <option value="">Select a recording…</option>
                        {dayRecordingOptions.map((o) => (
                          <option key={o.id} value={o.id}>
                            {o.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    {selectedSheetOption && (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-blue-50 px-3 py-2 text-xs text-blue-800 sm:col-span-2 dark:bg-blue-500/10 dark:text-blue-300">
                        <span>
                          <strong>Program:</strong> {selectedSheetOption.entry.program_name || "—"}
                        </span>
                        <a
                          href={selectedSheetOption.recording.url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 font-semibold underline"
                        >
                          Open Drive File <ExternalLink className="h-3 w-3" />
                        </a>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Course Information Card */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <FileSpreadsheet className="h-4.5 w-4.5 text-blue-600 dark:text-blue-400" />
                <h2 className="font-display text-base font-bold text-slate-900 dark:text-white">
                  Course Information
                </h2>
              </div>
              <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 dark:border-slate-700 dark:bg-slate-900">
                <button
                  type="button"
                  onClick={() => setCourseMode("catalog")}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                    courseMode === "catalog"
                      ? "bg-blue-600 text-white shadow-sm"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400"
                  }`}
                >
                  Select from Catalog
                </button>
                <button
                  type="button"
                  onClick={() => setCourseMode("csv")}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                    courseMode === "csv"
                      ? "bg-blue-600 text-white shadow-sm"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400"
                  }`}
                >
                  Upload CSV
                </button>
              </div>
            </div>

            {courseMode === "catalog" ? (
              catalogLoading ? (
                <div className="flex items-center gap-2 py-6 text-xs text-slate-500">
                  <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                  Loading course catalog…
                </div>
              ) : institutesList.length === 0 ? (
                <div className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-300">
                  Catalog could not be loaded from database. Please switch to "Upload CSV".
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                      Institution
                    </label>
                    <select
                      value={selectedInst}
                      onChange={(e) => {
                        setSelectedInst(e.target.value);
                        setSelectedCourse("");
                        setSelectedBatchNum("");
                      }}
                      className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                    >
                      <option value="">Select Institution…</option>
                      {institutesList.map((inst) => (
                        <option key={inst} value={inst}>
                          {inst}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                      Course
                    </label>
                    <select
                      value={selectedCourse}
                      disabled={!selectedInst}
                      onChange={(e) => {
                        setSelectedCourse(e.target.value);
                        setSelectedBatchNum("");
                      }}
                      className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                    >
                      <option value="">
                        {selectedInst ? "Select Course…" : "Select Institution first…"}
                      </option>
                      {coursesList.map((crs) => (
                        <option key={crs} value={crs}>
                          {crs}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                      Batch Number
                    </label>
                    <select
                      value={selectedBatchNum}
                      disabled={!selectedCourse}
                      onChange={(e) => setSelectedBatchNum(e.target.value)}
                      className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                    >
                      <option value="">
                        {selectedCourse ? "Select Batch…" : "Select Course first…"}
                      </option>
                      {batchesList.map((b) => (
                        <option key={b} value={b}>
                          {b}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )
            ) : (
              <label
                onDragEnter={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setIsDraggingCourse(true);
                }}
                onDragOver={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setIsDraggingCourse(true);
                }}
                onDragLeave={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  setIsDraggingCourse(false);
                }}
                onDrop={handleCourseDrop}
                className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors ${
                  isDraggingCourse
                    ? "border-blue-500 bg-blue-50 dark:border-blue-400 dark:bg-blue-500/15"
                    : "border-slate-200 bg-slate-50/70 hover:border-blue-400 hover:bg-blue-50/40 dark:border-slate-700 dark:bg-slate-900/40 dark:hover:border-blue-500"
                }`}
              >
                <Upload className="mb-2 h-6 w-6 text-blue-600 dark:text-blue-400" />
                <span className="text-sm font-semibold text-slate-800 dark:text-slate-200">
                  {courseFile
                    ? courseFile.name
                    : isDraggingCourse
                    ? "Drop your Course Data CSV here"
                    : "Drag & drop or click to upload Course Data CSV"}
                </span>
                <span className="mt-1 text-xs text-slate-500">CSV format only</span>
                <input
                  type="file"
                  className="hidden"
                  accept=".csv"
                  onChange={(e) => {
                    setFormError(null);
                    setCourseFile(e.target.files?.[0] || null);
                  }}
                />
              </label>
            )}
          </div>
        </div>

        {/* Right column: Call Metadata & Submit */}
        <div className="lg:col-span-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
            <h2 className="mb-4 font-display text-base font-bold text-slate-900 dark:text-white">
              Call Metadata
            </h2>

            <div className="space-y-4">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Domain <span className="text-red-500">*</span>
                </label>
                <select
                  value={domain}
                  onChange={(e) => setDomain(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                >
                  <option value="">Select a domain…</option>
                  {domains.map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Customer Name <span className="text-red-500">*</span>
                </label>
                <input
                  type="text"
                  required
                  value={customerName}
                  onChange={(e) => setCustomerName(e.target.value)}
                  placeholder="Prospect / learner name"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Sales Rep Name <span className="text-red-500">*</span>
                </label>
                <RepCombobox
                  reps={dynamicRepOptions.map((n) => ({
                    name: n,
                    rep_id: salesReps.find((r) => r.name === n)?.rep_id || "",
                  }))}
                  value={salesRepName}
                  required
                  placeholder="Start typing a sales rep name…"
                  onChange={(name, rid) => {
                    setSalesRepName(name);
                    if (rid !== undefined) {
                      setRepId(rid);
                    } else {
                      const match = salesReps.find((r) => r.name.toLowerCase() === name.trim().toLowerCase());
                      if (match) setRepId(match.rep_id);
                    }
                  }}
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Rep ID <span className="text-red-500">*</span>
                </label>
                <input
                  type="text"
                  required
                  value={repId}
                  onChange={(e) => setRepId(e.target.value)}
                  placeholder="Auto-filled from Sales Rep"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-400">
                  Call ID (Optional)
                </label>
                <input
                  type="text"
                  value={callId}
                  onChange={(e) => setCallId(e.target.value)}
                  placeholder="CRM or dialer call identifier"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                />
              </div>

              {formError && (
                <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
                  <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>{formError}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={submitting || Boolean(activePipelineId)}
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Play className="h-4 w-4" />
                )}
                {submitting ? "Starting Pipeline…" : "Run Pipeline"}
              </button>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
};
