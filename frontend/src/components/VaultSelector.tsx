"use client";

import React, { useState } from "react";
import { Lock, Plus, ShieldCheck, Trash2, X } from "lucide-react";
import { api, VaultSummary } from "@/lib/api";

interface VaultSelectorProps {
  vaults: VaultSummary[];
  activeAppId: string | null;
  onSelect: (appId: string) => void;
  onCreated: (vault: VaultSummary) => void;
  onDeleted: (appId: string) => void;
}

export function VaultSelector({
  vaults,
  activeAppId,
  onSelect,
  onCreated,
  onDeleted,
}: VaultSelectorProps) {
  const [openModal, setOpenModal] = useState(false);
  const [appId, setAppId] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [primaryLanguage, setPrimaryLanguage] = useState("java");
  const [sourcePath, setSourcePath] = useState("");
  const [docsPath, setDocsPath] = useState("");
  const [strictLocal, setStrictLocal] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeVault = vaults.find((v) => v.app_id === activeAppId) || null;

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const created = await api.createVault({
        app_id: appId.trim(),
        name: name.trim(),
        description: description.trim(),
        primary_language: primaryLanguage,
        source_path: sourcePath.trim() || undefined,
        docs_path: docsPath.trim() || undefined,
        strict_local_only: strictLocal,
      });
      onCreated(created);
      setOpenModal(false);
      setAppId("");
      setName("");
      setDescription("");
      setSourcePath("");
      setDocsPath("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create vault");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete() {
    if (!activeVault) return;
    if (!confirm(`Permanently delete isolated vault '${activeVault.name}' (${activeVault.app_id})?`)) {
      return;
    }
    await api.deleteVault(activeVault.app_id);
    onDeleted(activeVault.app_id);
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2 rounded-lg border border-slate-700/80 bg-slate-900/90 px-3 py-1.5">
          <Lock className="h-4 w-4 text-emerald-400" />
          <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
            Isolated App Vault:
          </span>
          <select
            value={activeAppId || ""}
            onChange={(e) => onSelect(e.target.value)}
            className="bg-transparent text-sm font-semibold text-slate-100 focus:outline-none"
          >
            {vaults.length === 0 && <option value="">No vaults yet</option>}
            {vaults.map((v) => (
              <option key={v.app_id} value={v.app_id} className="bg-slate-900 text-slate-100">
                {v.name} ({v.app_id})
              </option>
            ))}
          </select>
        </div>

        {activeVault && (
          <div className="flex items-center gap-2 text-xs">
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-medium ${
                activeVault.strict_local_only
                  ? "border border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border border-amber-500/30 bg-amber-500/10 text-amber-300"
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              {activeVault.strict_local_only ? "Strict Local-Only" : "Hybrid AI"}
            </span>
            <span className="rounded-md border border-slate-800 bg-slate-900 px-2 py-1 text-slate-300">
              {activeVault.file_count} files · {activeVault.chunk_count} chunks · {activeVault.bug_count} bugs
            </span>
          </div>
        )}

        <button
          onClick={() => setOpenModal(true)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white transition hover:bg-emerald-500"
        >
          <Plus className="h-4 w-4" />
          New App Vault
        </button>

        {activeVault && (
          <button
            onClick={handleDelete}
            title="Delete active vault"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-400 transition hover:border-rose-500/50 hover:text-rose-300"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      {openModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-lg rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-lg font-semibold text-white">Create Isolated App Vault</h2>
                <p className="text-xs text-slate-400">
                  Each application gets its own dedicated database, code index, and bug memory.
                </p>
              </div>
              <button onClick={() => setOpenModal(false)} className="text-slate-400 hover:text-white">
                <X className="h-5 w-5" />
              </button>
            </div>

            {error && (
              <div className="mb-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                {error}
              </div>
            )}

            <form onSubmit={handleCreate} className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    App ID (slug)
                  </label>
                  <input
                    required
                    placeholder="e.g. core-settlement"
                    value={appId}
                    onChange={(e) => setAppId(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Display Name
                  </label>
                  <input
                    required
                    placeholder="e.g. Core Settlement Service"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Primary Stack
                  </label>
                  <select
                    value={primaryLanguage}
                    onChange={(e) => setPrimaryLanguage(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                  >
                    <option value="java">Java / Spring / JSP</option>
                    <option value="python">Python</option>
                    <option value="typescript">JavaScript / TypeScript</option>
                    <option value="sql">SQL / Stored Procs</option>
                  </select>
                </div>
                <div className="flex items-end pb-2">
                  <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-200">
                    <input
                      type="checkbox"
                      checked={strictLocal}
                      onChange={(e) => setStrictLocal(e.target.checked)}
                      className="h-4 w-4 accent-emerald-500"
                    />
                    Strict Local-Only (Block Cloud APIs)
                  </label>
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Source Code Folder Path (optional, can add later)
                </label>
                <input
                  placeholder="/path/to/legacy-app/src"
                  value={sourcePath}
                  onChange={(e) => setSourcePath(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Documentation / Runbooks Folder Path (optional)
                </label>
                <input
                  placeholder="/path/to/legacy-app/docs"
                  value={docsPath}
                  onChange={(e) => setDocsPath(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Description
                </label>
                <input
                  placeholder="Legacy banking settlement processor"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setOpenModal(false)}
                  className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  {submitting ? "Creating..." : "Create Isolated Vault"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
