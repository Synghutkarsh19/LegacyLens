"use client";

import React, { useEffect, useState } from "react";
import { BookOpenCheck, History, Plus, Search, Trash2 } from "lucide-react";
import { api, AuditEvent, BugMemoryItem } from "@/lib/api";

interface BugMemoryPanelProps {
  appId: string;
  refreshToken: number;
  onChanged: () => void;
}

export function BugMemoryPanel({ appId, refreshToken, onChanged }: BugMemoryPanelProps) {
  const [bugs, setBugs] = useState<BugMemoryItem[]>([]);
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [query, setQuery] = useState("");
  const [showAdd, setShowAdd] = useState(false);

  const [title, setTitle] = useState("");
  const [sig, setSig] = useState("");
  const [trace, setTrace] = useState("");
  const [rootCause, setRootCause] = useState("");
  const [fixSummary, setFixSummary] = useState("");
  const [fixDiff, setFixDiff] = useState("");

  async function loadAll(q = query) {
    const [b, a] = await Promise.all([api.listBugs(appId, q), api.getAudit(appId)]);
    setBugs(b);
    setAudit(a);
  }

  useEffect(() => {
    loadAll("").catch(() => {});
  }, [appId, refreshToken]);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    await api.createBug(appId, {
      title,
      error_signature: sig,
      stack_trace: trace,
      root_cause: rootCause,
      fix_summary: fixSummary,
      fix_diff: fixDiff,
      verified: true,
    });
    setTitle("");
    setSig("");
    setTrace("");
    setRootCause("");
    setFixSummary("");
    setFixDiff("");
    setShowAdd(false);
    await loadAll();
    onChanged();
  }

  async function handleDelete(bugId: number) {
    await api.deleteBug(appId, bugId);
    await loadAll();
    onChanged();
  }

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <BookOpenCheck className="h-5 w-5 text-emerald-400" />
            <h3 className="text-base font-semibold text-white">
              Known Bug Fix Memory ({bugs.length})
            </h3>
          </div>

          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
              <input
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  loadAll(e.target.value).catch(() => {});
                }}
                placeholder="Filter bug memory..."
                className="rounded-lg border border-slate-700 bg-slate-950 py-1.5 pl-8 pr-3 text-xs text-white focus:border-emerald-500 focus:outline-none"
              />
            </div>
            <button
              onClick={() => setShowAdd((v) => !v)}
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
            >
              <Plus className="h-3.5 w-3.5" />
              Record Known Fix
            </button>
          </div>
        </div>

        {showAdd && (
          <form
            onSubmit={handleAdd}
            className="mb-5 space-y-2.5 rounded-xl border border-slate-700 bg-slate-950 p-4"
          >
            <div className="grid gap-2.5 md:grid-cols-2">
              <input
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Bug title"
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
              />
              <input
                required
                value={sig}
                onChange={(e) => setSig(e.target.value)}
                placeholder="Error signature (e.g. NullPointerException: currencyCode)"
                className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
              />
            </div>
            <textarea
              rows={3}
              value={trace}
              onChange={(e) => setTrace(e.target.value)}
              placeholder="Sample stack trace / log excerpt"
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
            />
            <textarea
              required
              rows={2}
              value={rootCause}
              onChange={(e) => setRootCause(e.target.value)}
              placeholder="Root cause"
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
            />
            <textarea
              required
              rows={2}
              value={fixSummary}
              onChange={(e) => setFixSummary(e.target.value)}
              placeholder="Verified fix solution"
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
            />
            <textarea
              rows={2}
              value={fixDiff}
              onChange={(e) => setFixDiff(e.target.value)}
              placeholder="Code patch / diff (optional)"
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowAdd(false)}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white"
              >
                Save Known Fix
              </button>
            </div>
          </form>
        )}

        {bugs.length === 0 ? (
          <p className="text-xs text-slate-400">
            No historical fixes recorded for this vault yet. When you resolve a bug in Triage, save it here for instant future matching.
          </p>
        ) : (
          <div className="space-y-3">
            {bugs.map((b) => (
              <div key={b.id} className="rounded-xl border border-slate-800 bg-slate-950 p-4">
                <div className="mb-2 flex items-start justify-between gap-3">
                  <div>
                    <div className="text-sm font-semibold text-white">{b.title}</div>
                    <div className="mt-0.5 font-mono text-xs text-amber-300">{b.error_signature}</div>
                  </div>
                  <div className="flex items-center gap-2 text-xs">
                    <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-emerald-300">
                      {b.hit_count} hit(s)
                    </span>
                    <button
                      onClick={() => handleDelete(b.id)}
                      className="text-slate-500 hover:text-rose-400"
                      title="Delete entry"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
                <p className="text-xs text-slate-300">
                  <strong className="text-slate-400">Root Cause:</strong> {b.root_cause}
                </p>
                <p className="mt-1 text-xs text-emerald-200">
                  <strong className="text-emerald-400">Verified Fix:</strong> {b.fix_summary}
                </p>
                {b.fix_diff && (
                  <pre className="mt-2 overflow-auto rounded-lg border border-slate-800 bg-slate-900 p-2.5 text-[11px] text-emerald-300">
                    {b.fix_diff}
                  </pre>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Local Vault Audit Trail */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="mb-3 flex items-center gap-2">
          <History className="h-4 w-4 text-slate-400" />
          <h4 className="text-sm font-semibold text-slate-200">
            Vault Security & Triage Audit Log (Recent {audit.length})
          </h4>
        </div>
        <div className="max-h-56 space-y-1.5 overflow-auto font-mono text-[11px]">
          {audit.length === 0 ? (
            <div className="text-slate-500">No audit events yet.</div>
          ) : (
            audit.map((ev, idx) => (
              <div
                key={idx}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-slate-950 px-3 py-1.5 text-slate-300"
              >
                <span className="text-emerald-300">{ev.event_type}</span>
                <span className="text-slate-500">{ev.timestamp}</span>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
