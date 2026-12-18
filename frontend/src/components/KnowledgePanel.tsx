"use client";

import React, { useEffect, useState } from "react";
import { Database, FolderGit2, RefreshCw, Search } from "lucide-react";
import { api, CodeCitation, IndexedFileEntry, IngestResult, VaultSummary } from "@/lib/api";

interface KnowledgePanelProps {
  vault: VaultSummary;
  onIndexed: () => void;
}

export function KnowledgePanel({ vault, onIndexed }: KnowledgePanelProps) {
  const [sourcePath, setSourcePath] = useState(vault.source_path || "");
  const [docsPath, setDocsPath] = useState(vault.docs_path || "");
  const [forceReindex, setForceReindex] = useState(false);
  const [indexing, setIndexing] = useState(false);
  const [ingestResult, setIngestResult] = useState<IngestResult | null>(null);
  const [files, setFiles] = useState<IndexedFileEntry[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchHits, setSearchHits] = useState<CodeCitation[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setSourcePath(vault.source_path || "");
    setDocsPath(vault.docs_path || "");
    setIngestResult(null);
    setSearchHits([]);
    api.listFiles(vault.app_id).then(setFiles).catch(() => setFiles([]));
  }, [vault.app_id, vault.source_path, vault.docs_path]);

  async function handleIngest(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setIndexing(true);
    try {
      const res = await api.ingestVault(vault.app_id, {
        source_path: sourcePath.trim() || undefined,
        docs_path: docsPath.trim() || undefined,
        force_reindex: forceReindex,
      });
      setIngestResult(res);
      const updatedFiles = await api.listFiles(vault.app_id);
      setFiles(updatedFiles);
      onIndexed();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Indexing failed");
    } finally {
      setIndexing(false);
    }
  }

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!searchQuery.trim()) return;
    const hits = await api.searchCode(vault.app_id, searchQuery.trim());
    setSearchHits(hits);
  }

  return (
    <div className="space-y-6">
      <form
        onSubmit={handleIngest}
        className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5"
      >
        <div className="mb-3 flex items-center gap-2">
          <FolderGit2 className="h-5 w-5 text-emerald-400" />
          <h3 className="text-base font-semibold text-white">
            Train & Index Application Code + Documentation
          </h3>
        </div>
        <p className="mb-4 text-xs text-slate-400">
          Only paths specified here are indexed into <strong>{vault.name}</strong>&apos;s isolated vault.
          Incremental SHA-256 hashing skips unchanged files automatically.
        </p>

        <div className="grid gap-3 md:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              Application Source Code Folder
            </label>
            <input
              value={sourcePath}
              onChange={(e) => setSourcePath(e.target.value)}
              placeholder="/path/to/app/src"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-emerald-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              Documentation / Runbooks Folder
            </label>
            <input
              value={docsPath}
              onChange={(e) => setDocsPath(e.target.value)}
              placeholder="/path/to/app/docs"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-emerald-500 focus:outline-none"
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={forceReindex}
              onChange={(e) => setForceReindex(e.target.checked)}
              className="h-4 w-4 accent-emerald-500"
            />
            Force full re-index (rebuild all AST & doc chunks)
          </label>
          <button
            type="submit"
            disabled={indexing}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-4 w-4 ${indexing ? "animate-spin" : ""}`} />
            {indexing ? "Indexing..." : "Index Application Vault"}
          </button>
        </div>

        {error && (
          <div className="mt-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
            {error}
          </div>
        )}

        {ingestResult && (
          <div className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-3.5 text-xs text-emerald-200">
            Scanned <strong>{ingestResult.files_scanned}</strong> files · Indexed{" "}
            <strong>{ingestResult.files_indexed}</strong> · Skipped unchanged{" "}
            <strong>{ingestResult.files_skipped_unchanged}</strong> · Created{" "}
            <strong>{ingestResult.chunks_created}</strong> chunks.
            {ingestResult.errors.length > 0 && (
              <div className="mt-1 text-amber-300">
                Warnings: {ingestResult.errors.join("; ")}
              </div>
            )}
          </div>
        )}
      </form>

      {/* Hybrid Code/Doc Search Preview */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
        <form onSubmit={handleSearch} className="mb-4 flex gap-2">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search symbols, Java classes, SQL, or runbook docs inside this vault..."
              className="w-full rounded-xl border border-slate-700 bg-slate-950 py-2 pl-9 pr-3 text-xs text-white focus:border-emerald-500 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 text-xs font-medium text-white hover:bg-slate-700"
          >
            Search Vault
          </button>
        </form>

        {searchHits.length > 0 && (
          <div className="mb-5 space-y-2.5">
            {searchHits.map((hit, idx) => (
              <div key={idx} className="rounded-xl border border-slate-800 bg-slate-950 p-3">
                <div className="mb-1 flex justify-between text-xs">
                  <span className="font-mono text-emerald-300">
                    {hit.file_path}:{hit.start_line}-{hit.end_line} ({hit.symbol_name})
                  </span>
                  <span className="text-slate-400">score {hit.score}</span>
                </div>
                <pre className="max-h-40 overflow-auto text-xs text-slate-300">{hit.snippet}</pre>
              </div>
            ))}
          </div>
        )}

        <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
          <Database className="h-3.5 w-3.5" />
          Indexed Files ({files.length})
        </div>
        <div className="max-h-64 overflow-auto rounded-xl border border-slate-800 bg-slate-950">
          {files.length === 0 ? (
            <div className="p-4 text-xs text-slate-500">No files indexed in this vault yet.</div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-900/70 text-slate-400">
                <tr>
                  <th className="px-3 py-2">File</th>
                  <th className="px-3 py-2">Type</th>
                  <th className="px-3 py-2">Chunks</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {files.map((f) => (
                  <tr key={f.file_path}>
                    <td className="px-3 py-1.5 font-mono text-slate-200">{f.file_path}</td>
                    <td className="px-3 py-1.5 text-slate-400">{f.language}</td>
                    <td className="px-3 py-1.5 text-slate-300">{f.chunk_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
