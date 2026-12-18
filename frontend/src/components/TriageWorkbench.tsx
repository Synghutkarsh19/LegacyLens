"use client";

import React, { useState } from "react";
import { FileText, Image as ImageIcon, MessageSquare, Send, Terminal } from "lucide-react";
import { api, InputMode, LLMProvider, TriageResponse } from "@/lib/api";
import { DiagnosisView } from "./DiagnosisView";

interface TriageWorkbenchProps {
  appId: string;
  defaultProvider: LLMProvider;
  onBugSaved: () => void;
}

const MODES: { id: InputMode; label: string; icon: React.ReactNode; hint: string }[] = [
  {
    id: "text",
    label: "Error Text / Stack Trace",
    icon: <Terminal className="h-4 w-4" />,
    hint: "Paste raw exception messages or Java/Spring stack traces.",
  },
  {
    id: "log_file",
    label: "Entire Log File",
    icon: <FileText className="h-4 w-4" />,
    hint: "Upload a .log, .txt, or JSON log file — LegacyLens strips noise and extracts error bursts.",
  },
  {
    id: "screenshot",
    label: "Error Screenshot",
    icon: <ImageIcon className="h-4 w-4" />,
    hint: "Upload a PNG/JPG screenshot of a terminal or UI error dialog.",
  },
  {
    id: "prompt",
    label: "Natural Language Prompt",
    icon: <MessageSquare className="h-4 w-4" />,
    hint: "Describe the bug or ask how a legacy module behaves.",
  },
];

export function TriageWorkbench({
  appId,
  defaultProvider,
  onBugSaved,
}: TriageWorkbenchProps) {
  const [mode, setMode] = useState<InputMode>("text");
  const [textInput, setTextInput] = useState("");
  const [extraContext, setExtraContext] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [redactPii, setRedactPii] = useState(true);
  const [providerOverride, setProviderOverride] = useState<LLMProvider | "">(defaultProvider);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<TriageResponse | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const effProv = (providerOverride || defaultProvider) as LLMProvider;
      let res: TriageResponse;
      if (mode === "log_file" || mode === "screenshot") {
        if (!selectedFile) {
          throw new Error(`Please choose a ${mode === "screenshot" ? "screenshot image" : "log file"} to upload.`);
        }
        res = await api.triageUpload(appId, selectedFile, mode, extraContext, effProv, redactPii);
      } else {
        if (!textInput.trim()) {
          throw new Error("Please enter error text or a prompt.");
        }
        res = await api.triageTextOrPrompt(appId, {
          input_mode: mode,
          content: textInput,
          extra_context: extraContext,
          llm_provider: effProv,
          redact_pii: redactPii,
        });
      }
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Triage failed");
    } finally {
      setLoading(false);
    }
  }

  const activeMeta = MODES.find((m) => m.id === mode)!;

  return (
    <div className="space-y-6">
      <form
        onSubmit={handleSubmit}
        className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 shadow-xl"
      >
        <div className="mb-4 flex flex-wrap gap-2">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              onClick={() => {
                setMode(m.id);
                setError(null);
              }}
              className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-medium transition ${
                mode === m.id
                  ? "bg-emerald-600 text-white shadow"
                  : "border border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-500"
              }`}
            >
              {m.icon}
              {m.label}
            </button>
          ))}
        </div>

        <p className="mb-3 text-xs text-slate-400">{activeMeta.hint}</p>

        {appId === "demo-bank-settlement" && mode === "text" && (
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-medium text-slate-400">Try sample scenario:</span>
            <button
              type="button"
              onClick={() =>
                setTextInput(
                  `2026-12-18 15:02:11,402 ERROR [http-nio-8080-exec-12] SettlementController - Wire failed\n` +
                    `java.lang.NullPointerException: Cannot invoke "String.trim()" because "currencyCode" is null\n` +
                    `\tat com.bank.payments.service.SettlementBatchService.processSettlement(SettlementBatchService.java:24)\n` +
                    `\tat com.bank.payments.controller.SettlementController.submitWire(SettlementController.java:33)`
                )
              }
              className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-300 hover:bg-emerald-500/20"
            >
              1. Known Bug (Instant Memory Match)
            </button>
            <button
              type="button"
              onClick={() =>
                setTextInput(
                  `2026-12-18 15:04:09,118 ERROR [http-nio-8080-exec-4] user=ops_lead@bankcorp.com ip=10.22.14.9 account_number=ACC44556677\n` +
                    `java.lang.ArithmeticException: Non-terminating decimal expansion; no exact representable decimal result.\n` +
                    `\tat java.base/java.math.BigDecimal.divide(BigDecimal.java:1780)\n` +
                    `\tat com.bank.payments.service.FeeCalculator.splitProcessingFee(FeeCalculator.java:21)\n` +
                    `\tat com.bank.payments.controller.SettlementController.submitWire(SettlementController.java:29)`
                )
              }
              className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 text-[11px] font-medium text-sky-300 hover:bg-sky-500/20"
            >
              2. New Bug + PII Redaction (AI + Code/Doc RAG)
            </button>
          </div>
        )}

        {(mode === "text" || mode === "prompt") && (
          <textarea
            rows={7}
            value={textInput}
            onChange={(e) => setTextInput(e.target.value)}
            placeholder={
              mode === "text"
                ? "Paste stack trace or error log here...\ne.g. java.lang.NullPointerException: Cannot invoke \"String.trim()\" because \"currencyCode\" is null\n\tat com.bank.payments.service.SettlementBatchService.processSettlement(SettlementBatchService.java:18)"
                : "Describe the bug or ask a question about this application's legacy code..."
            }
            className="w-full rounded-xl border border-slate-700 bg-slate-950 p-3.5 font-mono text-xs text-slate-100 placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none"
          />
        )}

        {(mode === "log_file" || mode === "screenshot") && (
          <div className="rounded-xl border border-dashed border-slate-700 bg-slate-950/70 p-6 text-center">
            <input
              type="file"
              accept={mode === "screenshot" ? "image/*" : ".log,.txt,.json,.out"}
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              className="mx-auto block text-xs text-slate-300 file:mr-4 file:rounded-lg file:border-0 file:bg-emerald-600 file:px-4 file:py-2 file:text-xs file:font-semibold file:text-white hover:file:bg-emerald-500"
            />
            {selectedFile && (
              <p className="mt-2 text-xs text-emerald-300">
                Selected: {selectedFile.name} ({Math.round(selectedFile.size / 1024)} KB)
              </p>
            )}
          </div>
        )}

        <div className="mt-3 grid gap-3 md:grid-cols-3">
          <input
            value={extraContext}
            onChange={(e) => setExtraContext(e.target.value)}
            placeholder="Optional context (e.g. happens during EOD batch run)"
            className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200 placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none md:col-span-2"
          />
          <select
            value={providerOverride}
            onChange={(e) => setProviderOverride(e.target.value as LLMProvider)}
            className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
          >
            <option value="ollama">Local Ollama (Air-Gapped)</option>
            <option value="gemini">Google Gemini</option>
            <option value="openai">OpenAI</option>
            <option value="anthropic">Anthropic Claude</option>
            <option value="mock">Offline Grounded Fallback (No LLM)</option>
          </select>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={redactPii}
              onChange={(e) => setRedactPii(e.target.checked)}
              className="h-4 w-4 accent-emerald-500"
            />
            Scrub PII, secrets, card/account numbers locally before triage
          </label>

          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            {loading ? "Analyzing Vault..." : "Diagnose Bug"}
          </button>
        </div>

        {error && (
          <div className="mt-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-300">
            {error}
          </div>
        )}
      </form>

      {result && <DiagnosisView result={result} onBugSaved={onBugSaved} />}
    </div>
  );
}
