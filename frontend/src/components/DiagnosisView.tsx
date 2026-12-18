"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  BookmarkPlus,
  CheckCircle2,
  Code2,
  Cpu,
  Shield,
  Sparkles,
  Zap,
} from "lucide-react";
import { api, TriageResponse } from "@/lib/api";

interface DiagnosisViewProps {
  result: TriageResponse;
  onBugSaved: () => void;
}

export function DiagnosisView({ result, onBugSaved }: DiagnosisViewProps) {
  const [showSaveForm, setShowSaveForm] = useState(false);
  const [title, setTitle] = useState(
    result.detected_exceptions[0]
      ? `Resolved ${result.detected_exceptions[0]}`
      : "Resolved Production Issue"
  );
  const [rootCause, setRootCause] = useState(result.diagnosis?.root_cause || "");
  const [fixSummary, setFixSummary] = useState(result.diagnosis?.suggested_fix || "");
  const [fixDiff, setFixDiff] = useState(result.diagnosis?.proposed_diff || "");
  const [ticketRef, setTicketRef] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedOk, setSavedOk] = useState(false);

  async function handleSaveToMemory(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await api.createBug(result.app_id, {
        title: title.trim(),
        error_signature:
          result.detected_exceptions[0] || result.redacted_error_text.split("\n")[0].slice(0, 180),
        stack_trace: result.redacted_error_text,
        root_cause: rootCause.trim(),
        fix_summary: fixSummary.trim(),
        fix_diff: fixDiff.trim(),
        affected_files: result.citations.slice(0, 3).map((c) => c.file_path),
        verified: true,
        ticket_ref: ticketRef.trim(),
      });
      setSavedOk(true);
      setShowSaveForm(false);
      onBugSaved();
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      {/* Privacy & Redaction Audit Strip */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-medium text-slate-300">
            <Shield className="h-4 w-4 text-emerald-400" />
            <span>
              Local Privacy Scrubber:{" "}
              <strong className="text-emerald-300">
                {result.redaction_report.total_redactions} sensitive item(s) redacted
              </strong>
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {result.redaction_report.findings.map((f) => (
              <span
                key={f.category}
                className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300"
              >
                {f.category}: {f.count}
              </span>
            ))}
          </div>
        </div>
        <details className="mt-2">
          <summary className="cursor-pointer text-xs text-slate-400 hover:text-slate-200">
            View normalized & scrubbed error payload
          </summary>
          <pre className="mt-2 max-h-48 overflow-auto rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs text-slate-300">
            {result.redacted_error_text}
          </pre>
        </details>
      </div>

      {/* Known Bug Instant Match */}
      {result.resolution_source === "bug_memory" && result.bug_match.bug && (
        <div className="rounded-2xl border border-emerald-500/40 bg-emerald-950/20 p-5 shadow-lg">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Zap className="h-5 w-5 text-emerald-400" />
              <h3 className="text-base font-semibold text-emerald-200">
                Instant Known-Bug Match Found
              </h3>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <span className="rounded-full bg-emerald-500/20 px-2.5 py-0.5 font-medium text-emerald-300">
                {result.bug_match.match_type} · {Math.round(result.bug_match.confidence * 100)}% match
              </span>
              <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-slate-300">
                Seen {result.bug_match.bug.hit_count} time(s)
              </span>
            </div>
          </div>

          <p className="mb-3 text-sm font-medium text-white">{result.bug_match.bug.title}</p>

          <div className="grid gap-3 md:grid-cols-2">
            <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-3.5">
              <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Verified Root Cause
              </div>
              <p className="text-sm text-slate-200">{result.bug_match.bug.root_cause}</p>
            </div>
            <div className="rounded-xl border border-emerald-500/30 bg-slate-900/90 p-3.5">
              <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-emerald-400">
                Instant Fix Solution
              </div>
              <p className="text-sm text-emerald-100">{result.bug_match.bug.fix_summary}</p>
            </div>
          </div>

          {result.bug_match.bug.fix_diff && (
            <div className="mt-3">
              <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Verified Patch / Diff
              </div>
              <pre className="overflow-auto rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs text-emerald-300">
                {result.bug_match.bug.fix_diff}
              </pre>
            </div>
          )}
        </div>
      )}

      {/* New AI Diagnosis */}
      {result.resolution_source === "ai_diagnosis" && result.diagnosis && (
        <div className="rounded-2xl border border-sky-500/30 bg-slate-900/90 p-5 shadow-lg">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="h-5 w-5 text-sky-400" />
              <h3 className="text-base font-semibold text-white">
                New Bug — Code & Doc Grounded Diagnosis
              </h3>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1 rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-sky-300">
                <Cpu className="h-3.5 w-3.5" />
                {result.diagnosis.provider_used} ({result.diagnosis.model_used})
              </span>
              <span className="rounded-full border border-slate-700 bg-slate-950 px-2.5 py-0.5 text-slate-300">
                Confidence {Math.round(result.diagnosis.confidence * 100)}%
              </span>
            </div>
          </div>

          {result.diagnosis.uncertainty_notes && (
            <div className="mb-3 flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <span>{result.diagnosis.uncertainty_notes}</span>
            </div>
          )}

          <div className="space-y-3">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
              <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Likely Root Cause
              </div>
              <p className="text-sm font-medium text-white">{result.diagnosis.root_cause}</p>
              {result.diagnosis.explanation && (
                <p className="mt-1.5 text-sm text-slate-300">{result.diagnosis.explanation}</p>
              )}
            </div>

            <div className="rounded-xl border border-sky-500/20 bg-slate-950/70 p-3.5">
              <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-sky-400">
                Suggested Fix
              </div>
              <p className="text-sm text-slate-100">{result.diagnosis.suggested_fix}</p>
            </div>

            {result.diagnosis.proposed_diff && (
              <div>
                <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Proposed Patch
                </div>
                <pre className="overflow-auto rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs text-sky-300">
                  {result.diagnosis.proposed_diff}
                </pre>
              </div>
            )}

            {result.diagnosis.verification_steps.length > 0 && (
              <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
                <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Verification Checklist
                </div>
                <ul className="list-inside list-disc space-y-1 text-sm text-slate-300">
                  {result.diagnosis.verification_steps.map((step, i) => (
                    <li key={i}>{step}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div className="mt-4 flex items-center justify-between border-t border-slate-800 pt-3">
            {savedOk ? (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-400">
                <CheckCircle2 className="h-4 w-4" />
                Saved to Bug Fix Memory — future occurrences will resolve instantaneously!
              </span>
            ) : (
              <button
                onClick={() => setShowSaveForm((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20"
              >
                <BookmarkPlus className="h-4 w-4" />
                Save Verified Fix to Bug Memory
              </button>
            )}
          </div>

          {showSaveForm && (
            <form
              onSubmit={handleSaveToMemory}
              className="mt-3 space-y-2.5 rounded-xl border border-slate-700 bg-slate-950 p-4"
            >
              <div className="grid gap-2.5 md:grid-cols-2">
                <input
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Short bug title"
                  className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                />
                <input
                  value={ticketRef}
                  onChange={(e) => setTicketRef(e.target.value)}
                  placeholder="Ticket / PR ref (optional, e.g. JIRA-412)"
                  className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                />
              </div>
              <textarea
                required
                rows={2}
                value={rootCause}
                onChange={(e) => setRootCause(e.target.value)}
                placeholder="Confirmed root cause"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
              />
              <textarea
                required
                rows={2}
                value={fixSummary}
                onChange={(e) => setFixSummary(e.target.value)}
                placeholder="Verified fix instructions"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
              />
              <textarea
                rows={3}
                value={fixDiff}
                onChange={(e) => setFixDiff(e.target.value)}
                placeholder="Patch / diff (optional)"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowSaveForm(false)}
                  className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
                >
                  {saving ? "Saving..." : "Save to App Bug Memory"}
                </button>
              </div>
            </form>
          )}
        </div>
      )}

      {/* Grounded Code & Documentation Citations */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="mb-3 flex items-center gap-2">
          <Code2 className="h-4 w-4 text-slate-400" />
          <h4 className="text-sm font-semibold text-slate-200">
            Retrieved Code & Documentation Citations ({result.citations.length})
          </h4>
        </div>
        {result.citations.length === 0 ? (
          <p className="text-xs text-slate-400">
            No code/doc chunks matched yet. Index this application&apos;s repository in the Knowledge tab.
          </p>
        ) : (
          <div className="space-y-3">
            {result.citations.map((c, idx) => (
              <div
                key={`${c.file_path}-${c.start_line}-${idx}`}
                className="rounded-xl border border-slate-800 bg-slate-950/90 p-3"
              >
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="font-mono text-emerald-300">
                    {c.file_path}:{c.start_line}-{c.end_line}
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                      {c.symbol_type}: {c.symbol_name}
                    </span>
                    <span className="text-slate-400">score {c.score}</span>
                  </div>
                </div>
                <pre className="max-h-56 overflow-auto text-xs text-slate-300">{c.snippet}</pre>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
