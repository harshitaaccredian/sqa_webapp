"""
Transcripts tab and viewer for Call QA Reports.

Provides self-contained access, interactive viewing, real-time search,
and client-side download for both:
  1. The final cleaned VTT file (.cleaned.vtt)
  2. The initial STT / raw transcript file (.transcript.vtt / .txt / .json)
"""

from __future__ import annotations

import html
import os
import re
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def transcripts_css() -> str:
    """CSS styling for the Transcripts tab, cards, cue dialogue, and viewers."""
    return """
    /* ---- Transcripts Tab Styles ---- */
    .ts-wrap {
      display: flex;
      flex-direction: column;
      gap: 24px;
      margin-top: 8px;
    }

    .ts-header {
      background: #181d29;
      border: 1px solid #2b3040;
      border-radius: 12px;
      padding: 20px 24px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
    }
    .ts-header-title {
      font-size: 18px;
      font-weight: 700;
      color: #f1f5f9;
      margin: 0 0 6px 0;
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .ts-header-sub {
      font-size: 13px;
      color: #94a3b8;
      margin: 0;
      line-height: 1.45;
    }

    /* ---- Download Cards Grid ---- */
    .ts-cards-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 16px;
    }
    .ts-card {
      background: #1a202c;
      border: 1px solid #2d3748;
      border-radius: 12px;
      padding: 20px;
      display: flex;
      flex-direction: column;
      gap: 14px;
      position: relative;
      transition: border-color .15s ease, transform .15s ease;
    }
    .ts-card:hover {
      border-color: #4a5568;
      transform: translateY(-2px);
    }
    .ts-card.cleaned {
      border-left: 4px solid #10b981;
    }
    .ts-card.initial {
      border-left: 4px solid #3b82f6;
    }
    .ts-card-top {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 10px;
    }
    .ts-card-label {
      font-size: 14px;
      font-weight: 700;
      color: #f8fafc;
      margin: 0 0 4px 0;
    }
    .ts-card-tag {
      font-size: 11px;
      font-weight: 700;
      padding: 3px 9px;
      border-radius: 9999px;
      text-transform: uppercase;
      letter-spacing: .05em;
    }
    .ts-tag-cleaned {
      background: #064e3b;
      color: #6ee7b7;
      border: 1px solid #059669;
    }
    .ts-tag-initial {
      background: #1e3a5f;
      color: #93c5fd;
      border: 1px solid #2563eb;
    }
    .ts-card-fname {
      font-family: var(--mono, monospace);
      font-size: 12px;
      color: #cbd5e1;
      background: #111827;
      padding: 6px 10px;
      border-radius: 6px;
      border: 1px solid #374151;
      word-break: break-all;
    }
    .ts-card-desc {
      font-size: 12.5px;
      color: #94a3b8;
      line-height: 1.45;
      margin: 0;
      flex: 1;
    }
    .ts-card-stats {
      display: flex;
      gap: 12px;
      font-size: 12px;
      color: #64748b;
      border-top: 1px solid #2d3748;
      padding-top: 10px;
    }
    .ts-card-stats span b {
      color: #cbd5e1;
    }

    .ts-card-actions {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
    .ts-btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      padding: 9px 14px;
      border-radius: 7px;
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
      text-decoration: none;
      transition: all .15s ease;
      border: 1px solid transparent;
    }
    .ts-btn.primary {
      background: #2563eb;
      color: #ffffff;
      border-color: #3b82f6;
    }
    .ts-btn.primary:hover {
      background: #1d4ed8;
      color: #ffffff;
    }
    .ts-btn.primary.green {
      background: #059669;
      color: #ffffff;
      border-color: #10b981;
    }
    .ts-btn.primary.green:hover {
      background: #047857;
      color: #ffffff;
    }
    .ts-btn.secondary {
      background: #2d3748;
      color: #cbd5e1;
      border-color: #4a5568;
    }
    .ts-btn.secondary:hover {
      background: #374151;
      color: #ffffff;
    }

    /* ---- Viewer Controls ---- */
    .ts-controls-bar {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      background: #181d29;
      border: 1px solid #2b3040;
      border-radius: 10px;
      padding: 12px 18px;
    }
    .ts-view-switchers {
      display: flex;
      background: #0f172a;
      border: 1px solid #334155;
      border-radius: 8px;
      padding: 3px;
      gap: 4px;
    }
    .ts-switch-btn {
      background: transparent;
      border: none;
      color: #94a3b8;
      font-size: 12.5px;
      font-weight: 600;
      padding: 6px 14px;
      border-radius: 6px;
      cursor: pointer;
      transition: all .14s ease;
    }
    .ts-switch-btn.active {
      background: #2563eb;
      color: #ffffff;
      box-shadow: 0 1px 3px rgba(0,0,0,.3);
    }
    .ts-search-box {
      flex: 1 1 240px;
      max-width: 400px;
      position: relative;
    }
    .ts-search-input {
      width: 100%;
      background: #0f172a;
      border: 1px solid #334155;
      color: #f1f5f9;
      font-size: 13px;
      padding: 7px 12px 7px 32px;
      border-radius: 6px;
      outline: none;
      box-sizing: border-box;
      transition: border-color .15s ease;
    }
    .ts-search-input:focus {
      border-color: #3b82f6;
    }
    .ts-search-ico {
      position: absolute;
      left: 10px;
      top: 50%;
      transform: translateY(-50%);
      color: #64748b;
      pointer-events: none;
      font-size: 13px;
    }

    /* ---- Dialogue Cues List ---- */
    .ts-cue-list {
      display: flex;
      flex-direction: column;
      gap: 10px;
      max-height: 650px;
      overflow-y: auto;
      padding-right: 6px;
    }
    .ts-cue-list::-webkit-scrollbar {
      width: 7px;
    }
    .ts-cue-list::-webkit-scrollbar-track {
      background: #0f172a;
      border-radius: 4px;
    }
    .ts-cue-list::-webkit-scrollbar-thumb {
      background: #334155;
      border-radius: 4px;
    }
    .ts-cue {
      background: #181d29;
      border: 1px solid #252b3b;
      border-radius: 8px;
      padding: 12px 16px;
      display: flex;
      flex-direction: column;
      gap: 6px;
      transition: background .12s ease;
    }
    .ts-cue:hover {
      background: #1e2433;
    }
    .ts-cue-meta {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }
    .ts-speaker {
      font-size: 11px;
      font-weight: 700;
      letter-spacing: .04em;
      padding: 2px 8px;
      border-radius: 4px;
      text-transform: uppercase;
    }
    .ts-speaker.rep {
      background: #1e3a5f;
      color: #93c5fd;
      border: 1px solid #2563eb;
    }
    .ts-speaker.cust {
      background: #064e3b;
      color: #6ee7b7;
      border: 1px solid #059669;
    }
    .ts-speaker.other {
      background: #334155;
      color: #cbd5e1;
      border: 1px solid #475569;
    }
    .ts-time {
      font-family: var(--mono, monospace);
      font-size: 11px;
      color: #64748b;
    }
    .ts-text {
      font-size: 13.5px;
      color: #e2e8f0;
      line-height: 1.5;
      margin: 0;
    }
    .ts-text mark {
      background: #ca8a04;
      color: #ffffff;
      border-radius: 2px;
      padding: 0 3px;
    }

    /* ---- Raw Text Box ---- */
    .ts-raw-container {
      display: none;
    }
    .ts-raw-pre {
      background: #0f172a;
      border: 1px solid #334155;
      border-radius: 8px;
      padding: 16px;
      font-family: var(--mono, monospace);
      font-size: 12px;
      color: #cbd5e1;
      line-height: 1.55;
      white-space: pre-wrap;
      word-break: break-all;
      max-height: 650px;
      overflow-y: auto;
      margin: 0;
    }

    .ts-empty {
      background: #181d29;
      border: 1px dashed #334155;
      border-radius: 8px;
      padding: 40px 20px;
      text-align: center;
      color: #94a3b8;
      font-size: 13px;
    }
    """


def parse_vtt_cues(vtt_text: str) -> List[Dict[str, str]]:
    """Parse WEBVTT or SRT content into structured cues with speaker tags."""
    if not vtt_text:
        return []

    cues = []
    blocks = re.split(r"\n\s*\n", vtt_text.strip())

    for block in blocks:
        lines = [line.strip() for line in block.strip().split("\n") if line.strip()]
        if not lines:
            continue

        for idx, line in enumerate(lines):
            if "-->" in line:
                parts = line.split("-->")
                start = parts[0].strip().split(".")[0]
                end = parts[1].strip().split(".")[0]
                text_lines = lines[idx + 1 :]
                content = " ".join(text_lines).strip()

                speaker = "SPEAKER"
                speaker_match = re.match(r"^\[(.*?)\]:\s*(.*)", content, re.DOTALL)
                if speaker_match:
                    speaker = speaker_match.group(1).strip()
                    content = speaker_match.group(2).strip()

                cues.append(
                    {
                        "start": start,
                        "end": end,
                        "speaker": speaker,
                        "text": content,
                    }
                )
                break

    return cues


def resolve_transcripts(data: dict, report_json_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Resolve cleaned VTT and initial STT text and filenames from data, disk, or adjacent paths.
    """
    report = data.get("report", {}) or {}

    # 1. Cleaned VTT resolution
    cleaned_vtt = data.get("cleaned_vtt_content") or ""
    cleaned_name = data.get("cleaned_vtt_filename") or ""

    if not cleaned_vtt:
        cleaned_path = data.get("cleaned_vtt_path")
        if cleaned_path and os.path.exists(cleaned_path):
            try:
                cleaned_vtt = Path(cleaned_path).read_text(encoding="utf-8")
                cleaned_name = Path(cleaned_path).name
            except Exception:
                pass

    if not cleaned_vtt and report_json_path:
        base_dir = Path(report_json_path).parents[1]
        cleaned_files = list((base_dir / "transcript").glob("*.cleaned.vtt"))
        if cleaned_files:
            try:
                cleaned_vtt = cleaned_files[0].read_text(encoding="utf-8")
                cleaned_name = cleaned_files[0].name
            except Exception:
                pass

    if not cleaned_name:
        cleaned_name = report.get("transcript_file") or "transcript.cleaned.vtt"
    if not cleaned_name.endswith(".vtt"):
        cleaned_name += ".vtt"

    # 2. Initial STT resolution
    initial_stt = data.get("initial_stt_content") or ""
    initial_name = data.get("initial_stt_filename") or ""

    if not initial_stt:
        stt_path = data.get("initial_stt_path") or data.get("call_stt_file")
        if stt_path and os.path.exists(stt_path):
            try:
                initial_stt = Path(stt_path).read_text(encoding="utf-8")
                initial_name = Path(stt_path).name
            except Exception:
                pass

    if not initial_stt and report_json_path:
        base_dir = Path(report_json_path).parents[1]
        stt_files = list((base_dir / "stt_result").glob("*.transcript.vtt")) or list(
            (base_dir / "stt_result").glob("*.transcript.*")
        )
        if stt_files:
            try:
                initial_stt = stt_files[0].read_text(encoding="utf-8")
                initial_name = stt_files[0].name
            except Exception:
                pass

    if not initial_name:
        stem = Path(cleaned_name).stem.replace(".cleaned", "")
        initial_name = f"{stem}.transcript.vtt"

    return {
        "cleaned_vtt": cleaned_vtt,
        "cleaned_name": cleaned_name,
        "cleaned_cues": parse_vtt_cues(cleaned_vtt),
        "initial_stt": initial_stt,
        "initial_name": initial_name,
        "initial_cues": parse_vtt_cues(initial_stt),
    }


def render_transcripts_tab(data: dict, report_json_path: Optional[str] = None) -> Tuple[str, str]:
    """
    Generate the complete Transcripts tab HTML and badge string.

    Returns:
        (html_content, badge_text)
    """
    ts_data = resolve_transcripts(data, report_json_path)
    cleaned_vtt = ts_data["cleaned_vtt"]
    cleaned_name = ts_data["cleaned_name"]
    cleaned_cues = ts_data["cleaned_cues"]

    initial_stt = ts_data["initial_stt"]
    initial_name = ts_data["initial_name"]
    initial_cues = ts_data["initial_cues"]

    cleaned_words = len(cleaned_vtt.split()) if cleaned_vtt else 0
    initial_words = len(initial_stt.split()) if initial_stt else 0

    badge_text = (
        f"{len(cleaned_cues)} cues \u00b7 Cleaned & STT"
        if cleaned_cues
        else "Cleaned VTT + STT"
    )

    # Fallback Data URIs for offline/static compatibility
    cleaned_data_uri = (
        "data:text/vtt;charset=utf-8," + urllib.parse.quote(cleaned_vtt)
        if cleaned_vtt
        else "#"
    )
    initial_data_uri = (
        "data:text/vtt;charset=utf-8," + urllib.parse.quote(initial_stt)
        if initial_stt
        else "#"
    )

    e = html.escape

    # Render Cleaned Cues
    cleaned_cues_html = ""
    if cleaned_cues:
        for cue in cleaned_cues:
            sp = cue["speaker"].upper()
            if any(k in sp for k in ["SALES", "REP", "NUMAIR", "ASHI", "AGENT"]):
                sp_class = "rep"
            elif any(k in sp for k in ["CUSTOMER", "CUST", "PROSPECT", "SANTOSH", "VINOTH"]):
                sp_class = "cust"
            else:
                sp_class = "other"

            cleaned_cues_html += f"""
            <div class="ts-cue">
              <div class="ts-cue-meta">
                <span class="ts-speaker {sp_class}">{e(cue['speaker'])}</span>
                <span class="ts-time">{e(cue['start'])} &rarr; {e(cue['end'])}</span>
              </div>
              <p class="ts-text">{e(cue['text'])}</p>
            </div>
            """
    elif cleaned_vtt:
        cleaned_cues_html = f"""
        <div class="ts-cue">
          <pre class="ts-raw-pre">{e(cleaned_vtt)}</pre>
        </div>
        """
    else:
        cleaned_cues_html = '<div class="ts-empty">Cleaned transcript content is not available for this run.</div>'

    # Render Initial Cues
    initial_cues_html = ""
    if initial_cues:
        for cue in initial_cues:
            sp = cue["speaker"].upper()
            if any(k in sp for k in ["SALES", "REP", "NUMAIR", "ASHI", "AGENT"]):
                sp_class = "rep"
            elif any(k in sp for k in ["CUSTOMER", "CUST", "PROSPECT", "SANTOSH", "VINOTH"]):
                sp_class = "cust"
            else:
                sp_class = "other"

            initial_cues_html += f"""
            <div class="ts-cue">
              <div class="ts-cue-meta">
                <span class="ts-speaker {sp_class}">{e(cue['speaker'])}</span>
                <span class="ts-time">{e(cue['start'])} &rarr; {e(cue['end'])}</span>
              </div>
              <p class="ts-text">{e(cue['text'])}</p>
            </div>
            """
    elif initial_stt:
        initial_cues_html = f"""
        <div class="ts-cue">
          <pre class="ts-raw-pre">{e(initial_stt)}</pre>
        </div>
        """
    else:
        initial_cues_html = '<div class="ts-empty">Initial STT transcript content is not available for this run.</div>'

    tab_markup = f"""
    <div class="ts-wrap">
      <!-- Hidden textareas holding full raw content for Blob downloads and clipboard copy -->
      <textarea id="ts-cleaned-data" style="display:none;">{e(cleaned_vtt)}</textarea>
      <textarea id="ts-initial-data" style="display:none;">{e(initial_stt)}</textarea>

      <!-- Overview Header -->
      <div class="ts-header">
        <div>
          <h3 class="ts-header-title">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8l-6-6z" opacity=".2"/>
              <path d="M14 2v6h6M16 13H8M16 17H8M10 9H8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
            </svg>
            Call Transcripts & STT Output
          </h3>
          <p class="ts-header-sub">
            Access and download both the final cleaned diarized transcript and the raw speech-to-text output directly from this report.
          </p>
        </div>
      </div>

      <!-- Action & Download Cards -->
      <div class="ts-cards-grid">
        <!-- Cleaned VTT Card -->
        <div class="ts-card cleaned">
          <div class="ts-card-top">
            <div>
              <div class="ts-card-label">Final Cleaned Transcript</div>
              <div class="ts-card-fname">{e(cleaned_name)}</div>
            </div>
            <span class="ts-card-tag ts-tag-cleaned">Cleaned VTT</span>
          </div>
          <p class="ts-card-desc">
            Diarized transcript with speaker harmonization, hallucination removal, and verified timestamps used for scoring and compliance audits.
          </p>
          <div class="ts-card-stats">
            <span>Cues: <b>{len(cleaned_cues)}</b></span>
            <span>Words: <b>~{cleaned_words:,}</b></span>
            <span>Format: <b>WEBVTT (.vtt)</b></span>
          </div>
          <div class="ts-card-actions">
            <a class="ts-btn primary green" download="{e(cleaned_name)}" href="{cleaned_data_uri}"
               onclick="downloadTranscriptFile('ts-cleaned-data', '{e(cleaned_name)}', 'text/vtt;charset=utf-8'); return true;">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>
              Download Cleaned VTT
            </a>
            <button class="ts-btn secondary" onclick="copyTranscriptText('ts-cleaned-data', this)">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
              Copy Text
            </button>
          </div>
        </div>

        <!-- Initial STT Card -->
        <div class="ts-card initial">
          <div class="ts-card-top">
            <div>
              <div class="ts-card-label">Initial STT Transcript</div>
              <div class="ts-card-fname">{e(initial_name)}</div>
            </div>
            <span class="ts-card-tag ts-tag-initial">Raw STT</span>
          </div>
          <p class="ts-card-desc">
            Original speech-to-text transcript generated directly from the audio recording before heuristic cleaning and normalization.
          </p>
          <div class="ts-card-stats">
            <span>Cues: <b>{len(initial_cues)}</b></span>
            <span>Words: <b>~{initial_words:,}</b></span>
            <span>Format: <b>WEBVTT / Raw</b></span>
          </div>
          <div class="ts-card-actions">
            <a class="ts-btn primary" download="{e(initial_name)}" href="{initial_data_uri}"
               onclick="downloadTranscriptFile('ts-initial-data', '{e(initial_name)}', 'text/vtt;charset=utf-8'); return true;">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>
              Download Initial STT
            </a>
            <button class="ts-btn secondary" onclick="copyTranscriptText('ts-initial-data', this)">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
              Copy Text
            </button>
          </div>
        </div>
      </div>

      <!-- Transcript Viewer Controls -->
      <div class="ts-controls-bar">
        <div class="ts-view-switchers">
          <button id="ts-btn-switch-cleaned" class="ts-switch-btn active" onclick="switchTranscriptPane('cleaned')">
            Cleaned Transcript ({len(cleaned_cues)} cues)
          </button>
          <button id="ts-btn-switch-initial" class="ts-switch-btn" onclick="switchTranscriptPane('initial')">
            Initial STT ({len(initial_cues)} cues)
          </button>
        </div>

        <div class="ts-search-box">
          <span class="ts-search-ico">&telrec;</span>
          <input type="text" class="ts-search-input" placeholder="Search transcript text..." oninput="filterTranscriptCues(this.value)">
        </div>

        <div style="display:flex; gap:6px;">
          <button id="ts-btn-mode-dialogue" class="ts-btn secondary" style="padding:6px 11px;" onclick="setTranscriptMode('dialogue')">Dialogue View</button>
          <button id="ts-btn-mode-raw" class="ts-btn secondary" style="padding:6px 11px;" onclick="setTranscriptMode('raw')">Raw Source</button>
        </div>
      </div>

      <!-- Dialogue View Containers -->
      <div id="ts-pane-cleaned-dialogue" class="ts-cue-list">
        {cleaned_cues_html}
      </div>

      <div id="ts-pane-initial-dialogue" class="ts-cue-list" style="display:none;">
        {initial_cues_html}
      </div>

      <!-- Raw Source View Containers -->
      <div id="ts-pane-cleaned-raw" class="ts-raw-container">
        <pre class="ts-raw-pre">{e(cleaned_vtt)}</pre>
      </div>

      <div id="ts-pane-initial-raw" class="ts-raw-container">
        <pre class="ts-raw-pre">{e(initial_stt)}</pre>
      </div>
    </div>
    """ + TRANSCRIPT_JS

    return tab_markup, badge_text


TRANSCRIPT_JS = """
<script>
var currentTsPane = 'cleaned';
var currentTsMode = 'dialogue';

function switchTranscriptPane(pane) {
  currentTsPane = pane;
  var bClean = document.getElementById('ts-btn-switch-cleaned');
  var bInit = document.getElementById('ts-btn-switch-initial');
  if (bClean) bClean.classList.toggle('active', pane === 'cleaned');
  if (bInit) bInit.classList.toggle('active', pane === 'initial');
  updateTranscriptVisibility();
}

function setTranscriptMode(mode) {
  currentTsMode = mode;
  var bDiag = document.getElementById('ts-btn-mode-dialogue');
  var bRaw = document.getElementById('ts-btn-mode-raw');
  if (bDiag) bDiag.style.borderColor = mode === 'dialogue' ? '#3b82f6' : '#4a5568';
  if (bRaw) bRaw.style.borderColor = mode === 'raw' ? '#3b82f6' : '#4a5568';
  updateTranscriptVisibility();
}

function updateTranscriptVisibility() {
  var isCleaned = currentTsPane === 'cleaned';
  var isDialogue = currentTsMode === 'dialogue';

  var pCleanDiag = document.getElementById('ts-pane-cleaned-dialogue');
  var pInitDiag = document.getElementById('ts-pane-initial-dialogue');
  var pCleanRaw = document.getElementById('ts-pane-cleaned-raw');
  var pInitRaw = document.getElementById('ts-pane-initial-raw');

  if (pCleanDiag) pCleanDiag.style.display = (isCleaned && isDialogue) ? 'flex' : 'none';
  if (pInitDiag) pInitDiag.style.display = (!isCleaned && isDialogue) ? 'flex' : 'none';
  if (pCleanRaw) pCleanRaw.style.display = (isCleaned && !isDialogue) ? 'block' : 'none';
  if (pInitRaw) pInitRaw.style.display = (!isCleaned && !isDialogue) ? 'block' : 'none';
}

function filterTranscriptCues(query) {
  var q = query.trim().toLowerCase();
  var activeListId = currentTsPane === 'cleaned' ? 'ts-pane-cleaned-dialogue' : 'ts-pane-initial-dialogue';
  var container = document.getElementById(activeListId);
  if (!container) return;
  var cues = container.querySelectorAll('.ts-cue');
  cues.forEach(function(cue) {
    var text = cue.textContent.toLowerCase();
    if (!q || text.indexOf(q) !== -1) {
      cue.style.display = 'flex';
    } else {
      cue.style.display = 'none';
    }
  });
}

function downloadTranscriptFile(elementId, filename, mimeType) {
  try {
    var elem = document.getElementById(elementId);
    if (!elem) return;
    var text = elem.value;
    var blob = new Blob([text], {type: mimeType});
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function() { URL.revokeObjectURL(url); }, 500);
  } catch (e) {
    console.warn('Blob download error:', e);
  }
}

function copyTranscriptText(elementId, btn) {
  var elem = document.getElementById(elementId);
  if (!elem) return;
  navigator.clipboard.writeText(elem.value).then(function() {
    var orig = btn.innerHTML;
    btn.innerHTML = '<span style="color:#10b981;">&#10003; Copied!</span>';
    setTimeout(function() { btn.innerHTML = orig; }, 2000);
  }).catch(function() {
    alert('Could not copy to clipboard.');
  });
}
</script>
"""
