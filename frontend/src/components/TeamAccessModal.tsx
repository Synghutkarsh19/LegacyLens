"use client";

import React, { useEffect, useState } from "react";
import { Trash2, UserPlus, Users, X } from "lucide-react";
import { api, AuthUser, VaultSummary } from "@/lib/api";

interface TeamAccessModalProps {
  vaults: VaultSummary[];
  onClose: () => void;
}

export function TeamAccessModal({ vaults, onClose }: TeamAccessModalProps) {
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"admin" | "engineer" | "viewer">("engineer");
  const [allowedApps, setAllowedApps] = useState("*");
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    try {
      const list = await api.listUsers();
      setUsers(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users");
    }
  }

  useEffect(() => {
    refresh().catch(() => {});
  }, []);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const apps = allowedApps
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      await api.createUser({
        username: username.trim(),
        password,
        role,
        allowed_apps: apps.length ? apps : ["*"],
      });
      setUsername("");
      setPassword("");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    }
  }

  async function handleDelete(uname: string) {
    setError(null);
    try {
      await api.deleteUser(uname);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete user");
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-xl rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Users className="h-5 w-5 text-emerald-400" />
            <h2 className="text-lg font-semibold text-white">Team RBAC & Vault Access</h2>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <X className="h-5 w-5" />
          </button>
        </div>

        {error && (
          <div className="mb-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        <form onSubmit={handleCreate} className="mb-5 space-y-2.5 rounded-xl border border-slate-800 bg-slate-950 p-4">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-300">
            <UserPlus className="h-3.5 w-3.5 text-emerald-400" />
            Add Engineer or Viewer
          </div>
          <div className="grid gap-2.5 md:grid-cols-3">
            <input
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Username"
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            />
            <input
              required
              type="password"
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Password (min 6)"
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            />
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as "admin" | "engineer" | "viewer")}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            >
              <option value="engineer">Engineer (Triage & Index)</option>
              <option value="viewer">Viewer (Read-only)</option>
              <option value="admin">Admin (Full Control)</option>
            </select>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={allowedApps}
              onChange={(e) => setAllowedApps(e.target.value)}
              placeholder="Allowed app_ids (* or comma-separated)"
              className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
            />
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              Create User
            </button>
          </div>
          {vaults.length > 0 && (
            <p className="text-[11px] text-slate-500">
              Available vaults: {vaults.map((v) => v.app_id).join(", ")}
            </p>
          )}
        </form>

        <div className="max-h-56 space-y-2 overflow-auto">
          {users.map((u) => (
            <div
              key={u.username}
              className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950 px-3.5 py-2 text-xs"
            >
              <div>
                <span className="font-semibold text-white">{u.username}</span>{" "}
                <span className="ml-1.5 rounded bg-slate-800 px-2 py-0.5 text-[11px] text-emerald-300">
                  {u.role}
                </span>
                <span className="ml-2 text-slate-400">
                  vaults: {u.allowed_apps.join(", ")}
                </span>
              </div>
              <button
                onClick={() => handleDelete(u.username)}
                className="text-slate-500 hover:text-rose-400"
                title="Remove user"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
