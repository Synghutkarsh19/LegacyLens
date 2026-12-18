"use client";

import React, { useState } from "react";
import { ShieldAlert, X } from "lucide-react";
import { api, LLMProvider, RuntimeSettings } from "@/lib/api";

interface PrivacySettingsModalProps {
  settings: RuntimeSettings;
  onClose: () => void;
  onUpdated: (s: RuntimeSettings) => void;
}

export function PrivacySettingsModal({
  settings,
  onClose,
  onUpdated,
}: PrivacySettingsModalProps) {
  const [provider, setProvider] = useState<LLMProvider>(settings.llm_provider);
  const [model, setModel] = useState(settings.llm_model);
  const [visionModel, setVisionModel] = useState(settings.vision_model);
  const [ollamaUrl, setOllamaUrl] = useState(settings.ollama_base_url);
  const [strictLocal, setStrictLocal] = useState(settings.strict_local_only);
  const [redaction, setRedaction] = useState(settings.redaction_enabled);
  const [authEnabled, setAuthEnabled] = useState(settings.auth_enabled);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateSettings({
        llm_provider: provider,
        llm_model: model,
        vision_model: visionModel,
        ollama_base_url: ollamaUrl,
        strict_local_only: strictLocal,
        redaction_enabled: redaction,
        auth_enabled: authEnabled,
      });
      onUpdated(updated);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-5 w-5 text-emerald-400" />
            <h2 className="text-lg font-semibold text-white">Privacy & Hybrid AI Settings</h2>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSave} className="space-y-4">
          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}
          <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-950 p-3.5">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-200">
              <input
                type="checkbox"
                checked={redaction}
                onChange={(e) => setRedaction(e.target.checked)}
                className="h-4 w-4 accent-emerald-500"
              />
              Enable local PII, credential, JWT, and PAN scrubber
            </label>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-200">
              <input
                type="checkbox"
                checked={strictLocal}
                onChange={(e) => setStrictLocal(e.target.checked)}
                className="h-4 w-4 accent-emerald-500"
              />
              Global Strict Local-Only Mode (hard-block external cloud LLM calls)
            </label>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-200">
              <input
                type="checkbox"
                checked={authEnabled}
                onChange={(e) => setAuthEnabled(e.target.checked)}
                className="h-4 w-4 accent-emerald-500"
              />
              Enforce Team RBAC Authentication (requires admin account)
            </label>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Default LLM Provider
              </label>
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value as LLMProvider)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              >
                <option value="ollama">Local Ollama</option>
                <option value="gemini">Google Gemini ({settings.has_gemini_key ? "key set" : "no key"})</option>
                <option value="openai">OpenAI ({settings.has_openai_key ? "key set" : "no key"})</option>
                <option value="anthropic">Anthropic ({settings.has_anthropic_key ? "key set" : "no key"})</option>
                <option value="mock">Offline Grounded Fallback</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Model Name</label>
              <input
                value={model}
                onChange={(e) => setModel(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Ollama Base URL
              </label>
              <input
                value={ollamaUrl}
                onChange={(e) => setOllamaUrl(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Local Vision Model (Screenshots)
              </label>
              <input
                value={visionModel}
                onChange={(e) => setVisionModel(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              {saving ? "Saving..." : "Save Settings"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
