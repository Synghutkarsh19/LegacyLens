"use client";

import React, { useEffect, useState } from "react";
import { BookMarked, Cpu, FolderCode, LogOut, Settings, ShieldCheck, Users, Wrench } from "lucide-react";
import { api, AuthStatus, RuntimeSettings, setAuthToken, VaultSummary } from "@/lib/api";
import { BugMemoryPanel } from "@/components/BugMemoryPanel";
import { KnowledgePanel } from "@/components/KnowledgePanel";
import { PrivacySettingsModal } from "@/components/PrivacySettingsModal";
import { TeamAccessModal } from "@/components/TeamAccessModal";
import { TriageWorkbench } from "@/components/TriageWorkbench";
import { VaultSelector } from "@/components/VaultSelector";

type TabId = "triage" | "knowledge" | "memory";

export default function HomePage() {
  const [vaults, setVaults] = useState<VaultSummary[]>([]);
  const [activeAppId, setActiveAppId] = useState<string | null>(null);
  const [settings, setSettings] = useState<RuntimeSettings | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>("triage");
  const [showSettings, setShowSettings] = useState(false);
  const [showTeam, setShowTeam] = useState(false);
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null);
  const [loginUser, setLoginUser] = useState("");
  const [loginPass, setLoginPass] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [bootstrappingDemo, setBootstrappingDemo] = useState(false);

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault();
    setAuthError(null);
    try {
      const res = authStatus?.has_users
        ? await api.login({ username: loginUser, password: loginPass })
        : await api.setupInitialAdmin({ username: loginUser, password: loginPass });
      setAuthToken(res.access_token);
      setLoginPass("");
      await loadInitial();
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed");
    }
  }

  function handleLogout() {
    setAuthToken(null);
    loadInitial().catch(() => {});
  }

  async function handleLoadDemo() {
    setBootstrappingDemo(true);
    setBackendError(null);
    try {
      const demo = await api.bootstrapDemo();
      await loadInitial(demo.app_id);
      setActiveTab("triage");
    } catch (err) {
      setBackendError(err instanceof Error ? err.message : "Failed to load demo app");
    } finally {
      setBootstrappingDemo(false);
    }
  }

  async function loadInitial(preferAppId?: string | null) {
    try {
      setBackendError(null);
      const aStatus = await api.getAuthStatus();
      setAuthStatus(aStatus);
      if (aStatus.auth_enabled && !aStatus.current_user) {
        return;
      }
      const [vList, s] = await Promise.all([api.listVaults(), api.getSettings()]);
      setVaults(vList);
      setSettings(s);
      if (preferAppId && vList.some((v) => v.app_id === preferAppId)) {
        setActiveAppId(preferAppId);
      } else if (vList.length > 0 && (!activeAppId || !vList.some((v) => v.app_id === activeAppId))) {
        setActiveAppId(vList[0].app_id);
      } else if (vList.length === 0) {
        setActiveAppId(null);
      }
    } catch (err) {
      setBackendError(
        err instanceof Error
          ? `Backend unreachable (${err.message}). Make sure FastAPI is running on port 8000.`
          : "Backend unreachable"
      );
    }
  }

  useEffect(() => {
    loadInitial().catch(() => {});
  }, []);

  const activeVault = vaults.find((v) => v.app_id === activeAppId) || null;

  return (
    <div className="min-h-screen bg-[#070b14] text-slate-100">
      {/* Top Header */}
      <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-slate-950/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-3.5">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/15 ring-1 ring-emerald-500/40">
              <ShieldCheck className="h-5 w-5 text-emerald-400" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">LegacyLens AI</h1>
              <p className="text-[11px] text-slate-400">
                Single-App Isolated Code Intelligence & Bug-Fix Memory
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <VaultSelector
              vaults={vaults}
              activeAppId={activeAppId}
              onSelect={(id) => setActiveAppId(id)}
              onCreated={(v) => {
                loadInitial(v.app_id);
                setActiveTab("knowledge");
              }}
              onDeleted={() => loadInitial(null)}
            />

            <button
              onClick={() => setShowTeam(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-500"
            >
              <Users className="h-3.5 w-3.5" />
              Team RBAC
            </button>

            <button
              onClick={() => setShowSettings(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-500"
            >
              <Settings className="h-3.5 w-3.5" />
              Privacy & AI
            </button>

            {authStatus?.current_user && (
              <button
                onClick={handleLogout}
                title={`Signed in as ${authStatus.current_user.username} (${authStatus.current_user.role})`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:border-rose-500/50"
              >
                <LogOut className="h-3.5 w-3.5" />
                {authStatus.current_user.username}
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-5 py-6">
        {backendError && (
          <div className="mb-5 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-200">
            {backendError}
          </div>
        )}

        {authStatus?.auth_enabled && !authStatus.current_user ? (
          <div className="mx-auto max-w-md rounded-2xl border border-slate-800 bg-slate-900/80 p-6 shadow-2xl">
            <h2 className="text-lg font-semibold text-white">
              {authStatus.has_users ? "Sign In to LegacyLens AI" : "Create Initial Admin Account"}
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              {authStatus.has_users
                ? "RBAC vault access control is enabled for this deployment."
                : "Set up the first administrator account to unlock team RBAC."}
            </p>
            {authError && (
              <div className="mt-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                {authError}
              </div>
            )}
            <form onSubmit={handleAuthSubmit} className="mt-4 space-y-3">
              <input
                required
                value={loginUser}
                onChange={(e) => setLoginUser(e.target.value)}
                placeholder="Username"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
              <input
                required
                type="password"
                minLength={6}
                value={loginPass}
                onChange={(e) => setLoginPass(e.target.value)}
                placeholder="Password (min 6 characters)"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
              <button
                type="submit"
                className="w-full rounded-xl bg-emerald-600 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500"
              >
                {authStatus.has_users ? "Sign In" : "Create Admin & Continue"}
              </button>
            </form>
          </div>
        ) : !activeVault ? (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-10 text-center">
            <ShieldCheck className="mx-auto mb-3 h-10 w-10 text-emerald-400" />
            <h2 className="text-lg font-semibold text-white">
              Onboard Your First Isolated Application Vault
            </h2>
            <p className="mx-auto mt-2 max-w-xl text-sm text-slate-400">
              For banking and enterprise privacy, every application is trained and stored in its own
              isolated vault. Click <strong>New App Vault</strong> above to index your own codebase,
              or load our built-in legacy Java/Spring banking app to test immediately.
            </p>
            <div className="mt-5 flex justify-center">
              <button
                onClick={handleLoadDemo}
                disabled={bootstrappingDemo}
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-50"
              >
                {bootstrappingDemo ? "Indexing Demo App..." : "Load Demo Banking App (Java/Spring)"}
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-6">
            {/* Sub-navigation Tabs */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
              <div className="flex gap-2">
                <button
                  onClick={() => setActiveTab("triage")}
                  className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                    activeTab === "triage"
                      ? "bg-slate-800 text-emerald-300 ring-1 ring-emerald-500/40"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Wrench className="h-4 w-4" />
                  Bug Triage Workbench
                </button>
                <button
                  onClick={() => setActiveTab("knowledge")}
                  className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                    activeTab === "knowledge"
                      ? "bg-slate-800 text-emerald-300 ring-1 ring-emerald-500/40"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <FolderCode className="h-4 w-4" />
                  Code & Docs Knowledge ({activeVault.file_count})
                </button>
                <button
                  onClick={() => setActiveTab("memory")}
                  className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                    activeTab === "memory"
                      ? "bg-slate-800 text-emerald-300 ring-1 ring-emerald-500/40"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <BookMarked className="h-4 w-4" />
                  Bug Fix Memory ({activeVault.bug_count})
                </button>
              </div>

              {settings && (
                <div className="flex items-center gap-2 text-xs text-slate-400">
                  <Cpu className="h-3.5 w-3.5 text-slate-500" />
                  <span>
                    Provider: <strong className="text-slate-200">{settings.llm_provider}</strong> (
                    {settings.llm_model})
                  </span>
                  {settings.llm_provider === "ollama" && (
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        settings.ollama_reachable
                          ? "bg-emerald-500/15 text-emerald-300"
                          : "bg-amber-500/15 text-amber-300"
                      }`}
                    >
                      {settings.ollama_reachable ? "Ollama Ready" : "Ollama Offline"}
                    </span>
                  )}
                </div>
              )}
            </div>

            {activeTab === "triage" && (
              <TriageWorkbench
                appId={activeVault.app_id}
                defaultProvider={settings?.llm_provider || "ollama"}
                onBugSaved={() => {
                  setRefreshToken((t) => t + 1);
                  loadInitial(activeVault.app_id);
                }}
              />
            )}

            {activeTab === "knowledge" && (
              <KnowledgePanel
                vault={activeVault}
                onIndexed={() => loadInitial(activeVault.app_id)}
              />
            )}

            {activeTab === "memory" && (
              <BugMemoryPanel
                appId={activeVault.app_id}
                refreshToken={refreshToken}
                onChanged={() => loadInitial(activeVault.app_id)}
              />
            )}
          </div>
        )}
      </main>

      {showSettings && settings && (
        <PrivacySettingsModal
          settings={settings}
          onClose={() => setShowSettings(false)}
          onUpdated={(s) => setSettings(s)}
        />
      )}

      {showTeam && (
        <TeamAccessModal
          vaults={vaults}
          onClose={() => setShowTeam(false)}
        />
      )}
    </div>
  );
}
